import json
from datetime import datetime, timezone
import requests

STATE_FILE = "paper_state.json"
ASSETS = {
    "XAUT-USD": "tether-gold",
    "ETH-USD": "ethereum",
    "BTC-USD": "bitcoin",
}

LENGTH = 50
CAPITAL_PER_ASSET = 10000.0
ALLOC_PER_ASSET = 10000.0
SL_PCT = 0.005  # 0.5% risk (1 भाग)

RR_STEPS = [
    (2, 0.40, "TP_1:2"),  # 1:2 आल्यावर 40% बंद
    (3, 0.30, "TP_1:3"),  # 1:3 आल्यावर 30% बंद
    (5, 0.20, "TP_1:5"),  # 1:5 आल्यावर 20% बंद
    (7, 0.10, "TP_1:7"),  # 1:7 आल्यावर उरलेला 10% बंद
]


def load_state() -> dict:
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {
            "updated_at": None,
            "currency": "INR_PAPER",
            "wallets": {
                sym: {
                    "capital": CAPITAL_PER_ASSET,
                    "balance": CAPITAL_PER_ASSET,
                    "realized_pnl": 0.0,
                    "position": None,
                    "last_price": None,
                    "trend": "FLAT",
                    "trades": [],
                }
                for sym in ASSETS
            },
        }


def fetch_market_prices() -> dict:
    ids = ",".join(ASSETS.values())
    url = f"https://api.coingecko.com/api/v3/simple/price?ids={ids}&vs_currencies=usd"
    resp = requests.get(url, timeout=15)
    resp.raise_for_status()
    payload = resp.json()
    return {
        sym: float(payload[cg_id]["usd"])
        for sym, cg_id in ASSETS.items()
        if cg_id in payload and "usd" in payload[cg_id]
    }


def step_asset(wallet: dict, price: float) -> dict:
    capital = float(wallet.get("capital", CAPITAL_PER_ASSET))
    balance = float(wallet.get("balance", capital))
    realized_pnl = float(wallet.get("realized_pnl", 0.0))
    pos = wallet.get("position")
    trades = wallet.setdefault("trades", [])

    prev_price = wallet.get("last_price")
    trend = "FLAT"
    if prev_price is not None and prev_price > 0:
        if price > prev_price * 1.001:
            trend = "UP"
        elif price < prev_price * 0.999:
            trend = "DOWN"

    if isinstance(pos, dict) and "entry_price" in pos:
        side = pos.get("side", "LONG")
        sign = 1.0 if side == "LONG" else -1.0
        entry = float(pos["entry_price"])
        risk = max(float(pos.get("risk", entry * SL_PCT)), 1e-9)
        sl = float(pos.get("sl", entry - sign * risk))
        init_qty = float(pos.get("initial_qty", pos.get("qty", 0.0)))
        rem_qty = float(pos.get("qty", init_qty))
        hits = list(pos.get("hits", []))

        def close_part(frac: float, tag: str):
            nonlocal rem_qty, realized_pnl, balance
            part = min(init_qty * frac, rem_qty)
            if part <= 0:
                return
            pnl = (price - entry) * part * sign
            realized_pnl += pnl
            balance += pnl
            rem_qty = max(0.0, rem_qty - part)
            trades.append({
                "time": datetime.now(timezone.utc).isoformat(),
                "side": side,
                "tag": tag,
                "price": price,
                "pnl": round(pnl, 2),
            })

        sl_hit = (price <= sl) if side == "LONG" else (price >= sl)
        flip_hit = (side == "LONG" and trend == "DOWN") or (side == "SHORT" and trend == "UP")
        if sl_hit or flip_hit:
            close_part(1.0, "SL" if sl_hit else "FLIP")
            pos = None
        else:
            for mult, frac, tag in RR_STEPS:
                if tag in hits:
                    continue
                target = entry + sign * mult * risk
                hit = (price >= target) if side == "LONG" else (price <= target)
                if hit:
                    close_part(frac, tag)
                    hits.append(tag)
                    if tag == "TP_1:2":
                        sl = entry
            if rem_qty <= 1e-9:
                pos = None
            else:
                pos.update({
                    "sl": sl,
                    "qty": round(rem_qty, 8),
                    "hits": hits,
                })

    if pos is None and trend in ("UP", "DOWN"):
        side = "LONG" if trend == "UP" else "SHORT"
        sign = 1.0 if side == "LONG" else -1.0
        risk = max(price * SL_PCT, 1e-9)
        qty = (balance * 0.5) / price
        pos = {
            "side": side,
            "entry_price": price,
            "sl": price - sign * risk,
            "risk": risk,
            "initial_qty": round(qty, 8),
            "qty": round(qty, 8),
            "hits": [],
        }

    wallet.update({
        "capital": capital,
        "balance": round(balance, 2),
        "realized_pnl": round(realized_pnl, 2),
        "position": pos,
        "last_price": price,
        "trend": trend,
        "trades": trades[-30:],
    })
    return wallet


def main() -> None:
    state = load_state()
    prices = fetch_market_prices()
    wallets = state.setdefault("wallets", {})

    for sym in ASSETS:
        if sym not in wallets:
            wallets[sym] = {
                "capital": CAPITAL_PER_ASSET,
                "balance": CAPITAL_PER_ASSET,
                "realized_pnl": 0.0,
                "position": None,
                "last_price": None,
                "trend": "FLAT",
                "trades": [],
            }
        if sym in prices:
            step_asset(wallets[sym], prices[sym])

    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)

    print("updated:", state["updated_at"])


if __name__ == "__main__":
    main()
