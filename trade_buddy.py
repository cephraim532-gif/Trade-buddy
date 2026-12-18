import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
SYMBOLS = ["BTCUSD", "XAUUSD", "EURUSD"]


def send_telegram(text: str) -> None:
    if not TOKEN or not CHAT_ID:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID")
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": CHAT_ID, "text": text}).encode()
    req = urllib.request.Request(url, data=data, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        resp.read()


def main() -> None:
    now_utc = datetime.now(timezone.utc)
    in_window = 7 <= now_utc.hour < 16
    status = "IN 0700-1600 WINDOW" if in_window else "OUTSIDE 0700-1600 WINDOW"
    msg = (
        f"Trade Buddy (30m) | {now_utc.strftime('%Y-%m-%d %H:%M UTC')}\n"
        f"Session: {status}\n"
        f"Pairs: {', '.join(SYMBOLS)}\n"
        f"Rules: Range + PoC + AMD (connect live 30m feed next)."
    )
    send_telegram(msg)


if __name__ == "__main__":
    main()
