import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone


def _http_get_json(url: str, params: dict[str, object] | None = None, timeout: int = 20) -> list | dict:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "TradeBuddy/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_post_json(url: str, payload: dict[str, object], timeout: int = 20) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": "TradeBuddy/2.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_binance_btc_30m(limit: int = 30, testnet: bool = False) -> list[dict]:
    base = "https://testnet.binance.vision" if testnet else "https://api.binance.com"
    rows = _http_get_json(
        f"{base}/api/v3/klines",
        params={
            "symbol": "BTCUSDT",
            "interval": "30m",
            "limit": limit,
        },
    )
    candles = []
    # Binance returns chronological order: [open_time, open, high, low, close, volume, ...]
    for r in rows:
        ts_ms = int(r[0])
        ts_str = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        candles.append(
            {
                "time": ts_str,
                "open": float(r[1]),
                "high": float(r[2]),
                "low": float(r[3]),
                "close": float(r[4]),
                "volume": float(r[5]),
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


def format_ref_levels(state: str, lo: float, hi: float, poc: float) -> str:
    if state == "BULLISH AMD":
        return f" | Ref SL: <{lo:.2f} | Ref TP1: {poc:.2f} TP2: {hi:.2f}"
    if state == "BEARISH AMD":
        return f" | Ref SL: >{hi:.2f} | Ref TP1: {poc:.2f} TP2: {lo:.2f}"
    return ""


def send_telegram(text: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID; skipping send.")
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    _http_post_json(url, {"chat_id": chat_id, "text": text})


def main() -> None:
    now_utc = datetime.now(timezone.utc)
    in_window = 7 <= now_utc.hour < 16
    send_heartbeat = os.getenv("SEND_HEARTBEAT", "1") == "1"
    use_testnet = os.getenv("BINANCE_TESTNET", "0") == "1"

    candles = fetch_binance_btc_30m(limit=30, testnet=use_testnet)
    if len(candles) < 2:
        print("BTCUSDT: NO DATA")
        return

    state, lo, hi, poc, close, vorr9 = range_poc_amd_state(candles)
    ts = candles[-1]["time"]
    feed_tag = "TESTNET" if use_testnet else "BINANCE"

    line = (
        f"BTCUSDT ({ts}) [{feed_tag}]: {state} | R:{lo:.2f}-{hi:.2f} | "
        f"PoC:{poc:.2f} | V9:{vorr9:.2f} | C:{close:.2f}"
    )
    if state != "NO SETUP":
        line += format_ref_levels(state, lo, hi, poc)

    msg = "\n".join([
        f"Trade Buddy BTC 30m | {now_utc.strftime('%Y-%m-%d %H:%M UTC')}",
        f"Window: {'IN 0700-1600' if in_window else 'OUTSIDE 0700-1600'}",
        line,
    ])
    print(msg)

    if in_window and state != "NO SETUP":
        send_telegram(msg)
    elif in_window and send_heartbeat:
        send_telegram(msg + "\nStatus: NO SETUP (heartbeat)")


if __name__ == "__main__":
    main()
    
