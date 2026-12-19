import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone


def send_signed_webhook(event_type: str, payload: dict) -> None:
    url = os.getenv("BINANCE_WEBHOOK_URL", "").strip()
    secret = os.getenv("BINANCE_WEBHOOK_SECRET", "").strip()
    if not url:
        print(f"[webhook] skipped ({event_type}): BINANCE_WEBHOOK_URL not set")
        return

    body_dict = {
        "event": event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "dry_run": True,
        **payload,
    }
    raw_body = json.dumps(body_dict, separators=(",", ":"), sort_keys=True).encode("utf-8")

    headers = {
        "Content-Type": "application/json",
        "X-Webhook-Event": event_type,
    }
    if secret:
        sig = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        headers["X-Signature"] = sig
        headers["X-Webhook-Signature"] = f"sha256={sig}"

    req = urllib.request.Request(url, data=raw_body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            resp_text = resp.read().decode("utf-8", errors="replace")
            print(f"[webhook] {event_type} -> HTTP {resp.status}: {resp_text}")
    except urllib.error.HTTPError as e:
        err_text = e.read().decode("utf-8", errors="replace")
        print(f"[webhook] {event_type} -> HTTP {e.code}: {err_text}")
    except Exception as e:
        print(f"[webhook] {event_type} -> error: {e}")


def run_scan_and_heartbeat() -> None:
    candles = []
    source = "none"
    try:
        candles = fetch_twelvedata_btc_30m(outputsize=30) # type: ignore[name-defined]
        source = "twelvedata"
    except Exception as e:
        print(f"[scan] Twelve Data warning: {e}")

    latest_close = candles[-1]["close"] if candles else None
    latest_time = candles[-1]["time"] if candles else None
    print(f"[scan] source={source} candles={len(candles)} latest_time={latest_time} close={latest_close}")

    send_signed_webhook(
        event_type="heartbeat",
        payload={
            "symbol": "BTCUSDT",
            "timeframe": "30m",
            "source": source,
            "candles": len(candles),
            "latest_time": latest_time,
            "latest_close": latest_close,
        },
    )


if __name__ == "__main__":
    run_scan_and_heartbeat()
    
