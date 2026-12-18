import hashlib
import hmac


def send_binance_webhook(payload: dict[str, object]) -> None:
    url = os.getenv("BINANCE_WEBHOOK_URL", "").strip()
    secret = os.getenv("BINANCE_WEBHOOK_SECRET", "").strip()
    if not url or not secret:
        return

    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    req = urllib.request.Request(
        url,
        data=raw,
        headers={
            "Content-Type": "application/json",
            "X-TradeBuddy-Signature": sig,
            "User-Agent": "TradeBuddy-Webhook/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        print("Webhook response:", resp.status, resp.read().decode("utf-8", errors="replace")[:200])
        
