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
        feeds.append((label, fetch_twelvedata_30m(pair)))

    triggered = []
    for label, candles in feeds:
        if not candles:
            lines.append(f"{label}: NO DATA")
            print(lines[-1])
            continue

        state, lo, hi, poc, close, vorr9 = range_poc_amd_state(candles)
        fmt = ".5f" if label == "EUR/USD" else ".2f"
        ts = candles[-1]["time"]
        candle_dt = parse_utc_candle_time(ts)
        is_future = candle_dt is not None and candle_dt > now_utc
        flag = " [FUTURE_TS]" if is_future else ""

        line = (
            f"{label} ({ts}{flag}): {state} | R:{lo:{fmt}}-{hi:{fmt}} | "
            f"PoC:{poc:{fmt}} | V9:{vorr9:{fmt}} | C:{close:{fmt}}"
        )
        lines.append(line)
        print(line)

        if state != "NO SETUP" and not is_future:
            triggered.append(label)

    if in_window and triggered:
        send_telegram("\n".join(lines))
        print("Sent alert for:", ", ".join(triggered))
    elif in_window and send_heartbeat:
        send_telegram("\n".join(lines) + "\nStatus: NO SETUP (heartbeat)")
        print("Sent heartbeat status.")
    else:
        print("No alert sent (outside window, future candle, or no setup).")


if __name__ == "__main__":
    main()
        
