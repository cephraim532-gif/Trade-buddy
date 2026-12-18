import os
import time
from datetime import datetime, timezone
import requests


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
    url = "https://api.twelvedata.com/time_series"
    params = {
        "symbol": pair,
        "interval": "30min",
        "outputsize": outputsize,
        "apikey": api_key,
    }
    resp = requests.get(url, params=params, timeout=20)
    resp.raise_for_status()
    data = resp.json()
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
    resp = requests.post(url, json={"chat_id": chat_id, "text": text}, timeout=20)
    resp.raise_for_status()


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

        state, lo, hi, poc, close, vorr9 = range_
        
