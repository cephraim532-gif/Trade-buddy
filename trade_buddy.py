import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone


def _http_get_json(url: str, params: dict[str, object]) -> dict:
    query = urllib.parse.urlencode(params)
    full_url = f"{url}?{query}" if query else url
    req = urllib.request.Request(full_url, headers={"User-Agent": "TradeBuddy/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code}: {body}") from e


def fetch_twelvedata_btc_30m(outputsize: int = 60) -> list[dict]:
    api_key = os.getenv("TWELVEDATA_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Missing TWELVEDATA_API_KEY")

    data = _http_get_json(
        "https://api.twelvedata.com/time_series",
        params={
            "symbol": "BTC/USD",
            "interval": "30min",
            "outputsize": outputsize,
            "timezone": "UTC",
            "apikey": api_key,
        },
    )
    if not isinstance(data, dict) or data.get("status") == "error":
        raise RuntimeError(f"Twelve Data error: {data}")

    rows = data.get("values") or []
    candles = []
    for row in reversed(rows):
        candles.append(
            {
                "time": str(row["datetime"]),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": float(row.get("volume") or 0.0),
            }
        )
    return candles


def send_telegram_message(text: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("[telegram] skipped: missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID")
        return

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            print(f"[telegram] sent -> HTTP {resp.status}")
    except Exception as e:
        print(f"[telegram] error: {e}")


def compute_ema(values: list[float], period: int) -> list[float]:
    k = 2 / (period + 1)
    ema = [values[0]]
    for v in values[1:]:
        ema.append(v * k + ema[-1] * (1 - k))
    return ema


def run_signal_scan() -> None:
    candles = fetch_twelvedata_btc_30m(outputsize=60)
    closes = [float(c["close"]) for c in candles]
    if len(closes) < 25:
        print(f"[scan] not enough candles ({len(closes)})")
        return

    ema9 = compute_ema(closes, 9)
    ema21 = compute_ema(closes, 21)


    
