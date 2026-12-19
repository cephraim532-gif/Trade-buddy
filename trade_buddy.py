import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone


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
    candles = fetch_twelvedata_btc_30m(outputsize=60)  # type: ignore[name-defined]
    closes = [float(c["close"]) for c in candles]
    if len(closes) < 25:
        print(f"[scan] not enough candles ({len(closes)})")
        return

    ema9 = compute_ema(closes, 9)
    ema21 = compute_ema(closes, 21)

    prev_diff = ema9[-2] - ema21[-2]
    curr_diff = ema9[-1] - ema21[-1]
    latest_time = candles[-1]["time"]
    latest_close = closes[-1]

    print(f"[scan] 30m close={latest_close} ema9={ema9[-1]:.2f} ema21={ema21[-1]:.2f} time={latest_time}")

    signal = None
    if prev_diff <= 0 and curr_diff > 0:
        signal = "BUY"
    elif prev_diff >= 0 and curr_diff < 0:
        signal = "SELL"

    # Deduplicate per candle close so a manual re-run doesn't spam the same alert
    state_file = ".last_signal.json"
    last_key = ""
    if os.path.exists(state_file):
        try:
            with open(state_file, "r", encoding="utf-8") as f:
                last_key = json.load(f).get("key", "")
        except Exception:
            last_key = ""

    if signal:
        key = f"{latest_time}:{signal}"
        if key == last_key:
            print(f"[signal] already alerted for {key}")
            return

        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        msg = (
            f"Trade Buddy Alert — {signal} BTC/USD (30m)\n"
            f"Price: {latest_close}\n"
            f"EMA9: {ema9[-1]:.2f} | EMA21: {ema21[-1]:.2f}\n"
            f"Candle: {latest_time}\n"
            f"Time: {now_utc}\n"
            f"Check Exness chart & risk before entering."
        )
        send_telegram_message(msg)
        with open(state_file, "w", encoding="utf-8") as f:
            json.dump({"key": key}, f)
    else:
        print("[signal] no fresh EMA9/EMA21 crossover")


if __name__ == "__main__":
    run_signal_scan()
    
