import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone


def _http_get_json(url: str, params: dict[str, object] | None = None, timeout: int = 20) -> dict:
    if params:
        query = urllib.parse.urlencode(params)
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}{query}"
    req = urllib.request.Request(url, headers={"User-Agent": "TradeBuddy/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_post_json(url: str, payload: dict[str, object], timeout: int = 20) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "TradeBuddy/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_utc_candle_time(ts: str) -> datetime | None:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(ts, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def fetch_twelvedata_30m(pair: str, outputsize: int = 30) -> list[dict]:
    api_key = os.getenv("TWELVEDATA_API_KEY", "").strip()
    if not api_key:
        return []
    data = _http_get_json(
        "https://api.twelvedata.com/time_series",
        params={
            "symbol": pair,
            "interval": "30min",
            "outputsize": outputsize,
            "timezone": "UTC",
            "apikey": api_key,
        },
        timeout=20,
    )
    values = data.get("values") or []
    candles = []
    for row in reversed(values):
        candles.append(
            {
                "time": row["datetime"],
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": float(row.get("volume") or 1.0),
            }
        )
    return candles


def calc_vorr9(prior: list[dict], length: int = 9) -> float:
    closes = [c["close"] for c in prior[-length:]]
    return sum(closes) / len(closes) if closes else 0.0


def range_poc_amd_state(
    candles: list[dict], bins: int = 12, vorr9_length: int = 9
) -> tuple[str, float, float, float, float, float]:
    latest = candles[-1]
    prior = candles[:-1]
    hi = max(c["high"] for c in prior)
    lo = min(c["low"] for c in prior)
    step = (hi - lo) / bins if hi != lo else 1.0
    buckets = [0.0] * bins
    for c in prior:
        mid = (c["high"] + c["low"]) / 2
        idx = min(bins - 1, max(0, int((mid - lo) / step)))
        buckets[idx] += c["volume"]
    poc_idx = max(range(bins), key=lambda i: buckets[i])
    poc = lo + (poc_idx + 0.5) * step
    vorr9 = calc_vorr9(prior, vorr9_length)

    if latest["low"] < lo and latest["close"] > poc:
        state = "BULLISH AMD"
    elif latest["high"] > hi and latest["close"] < poc:
        state = "BEARISH AMD"
    else:
        state = "NO SETUP"

    return state, lo, hi, poc, latest["close"], vorr9


def send_telegram(text: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID; skipping send.")
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    _http_post_json(url, {"chat_id": chat_id, "text": text}, timeout=20)


def main() -> None:
    now_utc = datetime.now(timezone.utc)
    in_window = 7 <= now_utc.hour < 16
    send_heartbeat = os.getenv("SEND_HEARTBEAT", "1") == "1"

    lines = [
        f"Trade Buddy 30m | {now_utc.strftime('%Y-%m-%d %H:%M UTC')}",
        f"Window: {'IN 0700-1600' if in_window else 'OUTSIDE 0700-1600'}",
    ]

    feeds = []
    for pair in ("BTC/USD", "XAU/USD", "EUR/USD"):
        if feeds:
            time.sleep(20)
        label = "BTCUSD" if pair == "BTC/USD" else pair
        try:
            candles = fetch_twelvedata_30m(pair)
        except Exception as exc:
            print(f"Fetch error for {label}: {exc}")
            candles = []
        feeds.append((label, candles))

    triggered = []
    for label, candles in feeds:
        if len(candles) < 2:
            line = f"{label}: NO DATA"
            lines.append(line)
            print(line)
            continue

        state, lo, hi, poc, close, vorr9 = range_poc_amd_state(candles)
        fmt = ".5f" if label == "EUR/USD" else ".2f"
        ts = candles[-1]["time"]
        candle_dt = parse_utc_candle_time(ts)
        skew_seconds = (candle_dt - now_utc).total_seconds() if candle_dt else 0.0
        is_future = skew_seconds > 300
        flag = " [FUTURE_TS]" if is_future else ""

        line = (
            f"{label} ({ts}{flag}): {state} | R:{lo:{fmt}}-{hi:{fmt}} | "
            f"PoC:{poc:{fmt}} | V9:{vorr9:{fmt}} | C:{close:{fmt}}"
        )
        lines.append(line)
        print(line)

        if state != "NO SETUP" and not is_future:
            triggered.append(label)

    if in_window and triggered:
        send_telegram("\n".join(lines))
        print("Sent alert for:", ", ".join(triggered))
    elif in_window and send_heartbeat:
        send_telegram("\n".join(lines) + "\nStatus: NO SETUP (heartbeat)")
        print("Sent heartbeat status.")
    else:
        print("No alert sent (outside window, future candle, or no setup).")


if __name__ == "__main__":
    main()
        
