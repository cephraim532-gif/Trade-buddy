import hashlib
import hmac
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone


def _http_get_json(
    url: str, params: dict[str, object] | None = None, timeout: int = 20
) -> list | dict:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "TradeBuddy/2.4"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"HTTP {exc.code} from {url}: {detail}") from exc


def _http_post_json(url: str, payload: dict[str, object], timeout: int = 20) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": "TradeBuddy/2.4"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"HTTP {exc.code} from {url}: {detail}") from exc


def fetch_twelvedata_btc_30m(outputsize: int = 30) -> list[dict]:
    api_key = os.getenv("TWELVEDATA_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Missing TWELVEDATA_API_KEY secret.")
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
                "volume": float(row.get("volume") or 1.0),
            }
        )
    return candles


def fetch_coinbase_btc_30m(limit: int = 30) -> list[dict]:
    rows = _http_get_json
        
