import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
TD_KEY = os.environ.get("TWELVEDATA_API_KEY", "").strip()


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


def fetch_binance_30m(limit: int = 24) -> list[dict]:
    url = f"https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=30m&limit={limit}"
    rows = http_get_json(url)
    return [
        {
            "time": int(r[0]),
            "high": float(r[2]),
            "low": float(r[3]),
            "close": float(r[4]),
            "volume": float(r[5]),
        }
        for r in rows
    ]


def fetch_twelvedata_30m(symbol: str, outputsize: int = 24) -> list[dict]:
    if not TD_KEY:
        raise RuntimeError("Missing TWELVEDATA_API_KEY")
    params = urllib.parse.urlencode({
        "symbol": symbol,
        "interval": "30min",
        "outputsize": outputsize,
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


def range_poc_amd(candles: list[dict], bins: int = 12) -> tuple[str, float, float, float, float]:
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
    if latest["low"] < lo and latest["close"] > poc:
        state = "BULLISH AMD"
    elif latest["high"] > hi and latest["close"] < poc:
        state = "BEARISH AMD"
    else:
        state = "NO SETUP"
    return state, lo, hi, poc, latest["close"]


def main() -> None:
    now_utc = datetime.now(timezone.utc)
    in_window = 7 <= now_utc.hour < 16
    lines = [
        f"Trade Buddy 30m | {now_utc.strftime('%Y-%m-%d %H:%M UTC')}",
        f"Window: {'IN 0700-1600' if in_window else 'OUTSIDE 0700-1600'}",
    ]
    feeds = [("BTCUSD", fetch_binance_30m(24))]
    for pair in ("XAU/USD", "EUR/USD"):
        time.sleep(9)
        feeds.append((pair, fetch_twelvedata_30m(pair, 24)))

    triggered = []
    for label, candles in feeds:
        state, lo, hi, poc, close = range_poc_amd(candles)
        lines.append(f"{label}: {state} | R:{lo:.2f}-{hi:.2f} | PoC:{poc:.2f} | C:{close:.2f}")
        print(lines[-1])
        if state != "NO SETUP":
            triggered.append(label)

    if in_window and triggered:
        send_telegram("\n".join(lines))
        print("Sent alert for:", ", ".join(triggered))
    else:
        print("No alert sent (outside window or no setup).")


if __name__ == "__main__":
    main()
    
