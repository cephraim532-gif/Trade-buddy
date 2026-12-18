import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from flask import Flask, jsonify, request

app = Flask(__name__)

SEEN_SIGNALS: dict[str, float] = {}
SIGNAL_TTL_SECONDS = 86400


def _prune_seen_signals() -> None:
    now = time.time()
    expired = [k for k, ts in SEEN_SIGNALS.items() if now - ts > SIGNAL_TTL_SECONDS]
    for k in expired:
        SEEN_SIGNALS.pop(k, None)


def _verify_signature(raw_body: bytes, signature: str, secret: str) -> bool:
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def _place_binance_spot_order(payload: dict) -> dict:
    api_key = os.getenv("BINANCE_API_KEY", "").strip()
    api_secret = os.getenv("BINANCE_API_SECRET", "").strip()
    base_url = os.getenv("BINANCE_BASE_URL", "https://api.binance.com").rstrip("/")
    quote_usdt = os.getenv("ORDER_QUOTE_USDT", "15").strip()

    if not api_key or not api_secret:
        raise RuntimeError("Missing BINANCE_API_KEY or BINANCE_API_SECRET on receiver.")

    symbol = str(payload.get("symbol", "BTCUSDT")).upper()
    side = str(payload.get("side", "")).upper()
    if side not in ("BUY", "SELL"):
        raise ValueError(f"Unsupported side: {side}")

    timestamp_ms = int(time.time() * 1000)
    params = {
        "symbol": symbol,
        "side": side,
        "type": "MARKET",
        "quoteOrderQty": quote_usdt,
        "recvWindow": 5000,
        "timestamp": timestamp_ms,
    }
    query = urllib.parse.urlencode(params)
    sig = hmac.new(
        api_secret.encode("utf-8"), query.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    url = f"{base_url}/api/v3/order?{query}&signature={sig}"

    req = urllib.request.Request(
        url,
        data=b"",
        headers={"X-MBX-APIKEY": api_key, "User-Agent": "TradeBuddyReceiver/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"Binance HTTP {exc.code}: {detail}") from exc


@app.get("/health")
def health():
    return jsonify({"status": "ok", "dry_run": os.getenv("DRY_RUN", "1") == "1"})


@app.post("/webhook/trade-buddy")
def trade_buddy_webhook():
    secret = os.getenv("BINANCE_WEBHOOK_SECRET", "").strip()
    sig = request.headers.get("X-TradeBuddy-Signature", "")
    raw_body = request.get_data()

    if not _verify_signature(raw_body, sig, secret):
        return jsonify({"status": "unauthorized"}), 401

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        return jsonify({"status": "invalid_json"}), 400

    signal_id = str(payload.get("signal_id", "")).strip()
    if not signal_id:
        return jsonify({"status": "missing_signal_id"}), 400

    _prune_seen_signals()
    if signal_id in SEEN_SIGNALS:
        return jsonify({"status": "ignored_duplicate", "signal_id": signal_id}), 200

    SEEN_SIGNALS[signal_id] = time.time()

    dry_run = os.getenv("DRY_RUN", "1").strip() == "1"
    if dry_run:
        print(f"DRY_RUN ORDER: {json.dumps(payload)}", flush=True)
        return jsonify({"status": "dry_run", "signal_id": signal_id}), 200

    try:
        order_resp = _place_binance_spot_order(payload)
        print(f"LIVE ORDER: {json.dumps(order_resp)}", flush=True)
        return jsonify({"status": "submitted", "signal_id": signal_id}), 200
    except Exception as exc:
        SEEN_SIGNALS.pop(signal_id, None)
        print(f"ORDER ERROR: {exc}", flush=True)
        return jsonify({"status": "error", "detail": str(exc)}), 502
  
