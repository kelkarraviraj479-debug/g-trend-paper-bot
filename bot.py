import json
import os
import requests
import pandas as pd

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
SYMBOL = os.getenv("SYMBOL", "ETH-USD")
STATE_FILE = "paper_state.json"

def load_state():
    try:
        with open(STATE_FILE, "r") as f:
            return json.load(f)
    except FileNotFoundError:
        return {
            "balance": 10000.0,
            "position": None,
            "trades": 0,
            "wins": 0,
            "losses": 0,
            "last_signal": None,
            "cooldown": 0,
        }

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

def send_telegram(msg: str):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    r = requests.post(url, json={"chat_id": CHAT_ID, "text": msg, "parse_mode": "HTML"}, timeout=15)
    r.raise_for_status()

def fetch_closes(symbol: str, granularity: int = 300, limit: int = 120) -> list[float]:
    url = f"https://api.exchange.coinbase.com/products/{symbol}/candles"
    r = requests.get(url, params={"granularity": granularity}, timeout=15)
    r.raise_for_status()
    rows = r.json()[:limit]
    rows.reverse()  # जुन्यापासून नवीन कॅन्डलपर्यंत
    return [float(row[4]) for row in rows]  # close price

def compute_signal(closes: list[float]):
    s = pd.Series(closes)
    if len(s) < 55:
        return None
    gtrend = s.rolling(50).mean()
    prev_diff = s.iloc[-2] - gtrend.iloc[-2]
    curr_diff = s.iloc[-1] - gtrend.iloc[-1]
    if prev_diff <= 0 and curr_diff > 0:
        return "BUY"
    if prev_diff >= 0 and curr_diff < 0:
        return "SELL"
    return None

def main():
    closes = fetch_closes(SYMBOL)
    price = closes[-1]
    state = load_state()

    if state["cooldown"] > 0:
        state["cooldown"] -= 1

    pos = state["position"]
    fee_rate = 0.0005

    if pos:
        closed_reason = None
        pnl = 0.0
        if pos["side"] == "BUY":
            if price <= pos["sl"]:
                pnl = (pos["sl"] - pos["entry"]) * pos["qty"]
                closed_reason = "SL Hit"
            elif price >= pos["tp"]:
                pnl = (pos["tp"] - pos["entry"]) * pos["qty"]
                closed_reason = "TP Hit"
        else:
            if price >= pos["sl"]:
                pnl = (pos["entry"] - pos["sl"]) * pos["qty"]
                closed_reason = "SL Hit"
            elif price <= pos["tp"]:
                pnl = (pos["entry"] - pos["tp"]) * pos["qty"]
                closed_reason = "TP Hit"

        if closed_reason:
            fee = (pos["entry"] + price) * pos["qty"] * fee_rate
            net_pnl = pnl - fee
            state["balance"] += net_pnl
            state["trades"] += 1
            state["wins"] += 1 if net_pnl >= 0 else 0
            state["losses"] += 0 if net_pnl >= 0 else 1
            state["position"] = None
            state["cooldown"] = 3
            save_state(state)
            send_telegram(
                f"<b>[EXIT - {closed_reason}]</b> {SYMBOL}\n"
                f"{pos['side']} | {pos['entry']:.2f} → {price:.2f}\n"
                f"Net P&L: <b>{net_pnl:+.2f}</b> | Bal: <b>{state['balance']:.2f}</b>"
            )
            return

    sig = compute_signal(closes)
    if sig and pos is None and state["cooldown"] == 0 and sig != state["last_signal"]:
        risk_amt = state["balance"] * 0.02
        sl_pct, tp_pct = 0.01, 0.02
        qty = risk_amt / (price * sl_pct)
        sl = price * (1 - sl_pct) if sig == "BUY" else price * (1 + sl_pct)
        tp = price * (1 + tp_pct) if sig == "BUY" else price * (1 - tp_pct)

        state["position"] = {"side": sig, "entry": price, "qty": qty, "sl": sl, "tp": tp}
        state["last_signal"] = sig
        save_state(state)
        send_telegram(
            f"<b>[ENTRY - {sig}]</b> {SYMBOL}\n"
            f"Entry: {price:.2f} | SL: {sl:.2f} | TP: {tp:.2f}\n"
            f"Bal: {state['balance']:.2f}"
        )

if __name__ == "__main__":
    main()
