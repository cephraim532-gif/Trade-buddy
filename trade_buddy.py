import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
TD_KEY = os.environ.get("TWELVEDATA_API_KEY", "").strip()

VORR9_LOOKBACK = 9


def http_get_json(url: str) -> dict | list:
    req = urllib.request.Request(url, headers={"User-Agent": "TradeBuddy/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode())


def send_telegram(text: str) -> None:
    if not TELEGRAM_TOKEN or not CHAT_ID:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID")
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": CHAT_ID, "text": text}).encode()
    req = urllib.request.Request(url, data=data, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        resp.read()


def fetch_twelvedata_30m(symbol: str, outputsize: int = 24) -> list[dict]:
    if not TD_KEY:
        raise RuntimeError("Missing TWELVEDATA_API_KEY")
    params = urllib.parse.urlencode({
        "symbol": symbol,
        "interval": "30min",
        "outputsize": outputsize,
        "timezone": "UTC",
        "apikey": TD_KEY,
    })
    data = http_get_json(f"https://api.twelvedata.com/time_series?{params}")
    if not isinstance(data, dict) or data.get("status") == "error":
        raise RuntimeError(f"Twelve Data error for {symbol}: {data}")
    values = list(reversed(data.get("values", [])))
    return [
        {
            "time": row["datetime"],
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row.get("volume") or 1.0),
        }
        for row in values
    ]


def parse_utc_candle_time(ts: str) -> datetime | None:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(ts, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def calc_vorr9(candles: list[dict], length: int = VORR9_LOOKBACK) -> float:
    window = candles[-length:] if len(candles) >= length else candles
    return sum(c["close"] for c in window) / len(window)


def range_poc_amd(
    candles: list[dict], bins: int = 12, vorr9_length: int = VORR9_LOOKBACK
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
    poc = lo + (max(range(bins), key=lambda i: buckets[i]) + 0.5) * step
    vorr9 = calc_vorr9(prior, vorr9_length)
    if latest["low"] < lo and latest["close"] > poc:
        state = "BULLISH AMD"
    elif latest["high"] > hi and latest["close"] < poc:
        state = "BEARISH AMD"
    else:
        state = "NO SETUP"
    return state, lo, hi, poc, latest["close"], vorr9


def main() -> None:
    now_utc = datetime.now(timezone.utc)
    in_window = 7 <= now_utc.hour < 16
    lines = [
        f"Trade Buddy 30m | {now_utc.strftime('%Y-%m-%d %H:%M UTC')}",
        f"Window: {'IN 0700-1600' if in_window else 'OUTSIDE 0700-1600'}",
    ]
    feeds = []
    for pair in ("BTC/USD", "XAU/USD", "EUR/USD"):
        if feeds:
            time.sleep(20)
        label = "BTCUSD" if pair == "BTC/USD" else pair
        feeds.append((label, fetch_twelvedata_30m(pair, 24)))

    triggered = []
    for label, candles in feeds:
        state, lo, hi, poc, close, vorr9 = range_poc_amd(candles)
        fmt = ".5f" if label == "EUR/USD" else ".2f"
        ts = candles[-1]["time"]
        candle_dt = parse_utc_candle_time(ts)
        is_future = candle_dt is not None and candle_dt > now_utc
        flag = " [FUTURE_TS]" if is_future else ""
        lines.append(
            f"{label} ({ts}{flag}): {state} | R:{lo:{fmt}}-{hi:{fmt}} | "
            f"PoC:{poc:{fmt}} | V9:{vorr9:{fmt}} | C:{close:{fmt}}"
        )
        print(lines[-1])
        if state != "NO SETUP" and not is_future:
            triggered.append(label)

    if in_window and triggered:
        send_telegram("\n".join(lines))
        print("Sent alert for:", ", ".join(triggered))
    else:
        print("No alert sent (outside window, future candle, or no setup).")


if __name__ == "__main__":
    main()
            
