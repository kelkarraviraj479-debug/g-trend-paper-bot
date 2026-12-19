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
    return {sym: float(payload[cg_id]["usd"]) for sym, cg_id in ASSETS.items() if cg_id in payload}


def step_asset(wallet: dict, price: float) -> dict:
    capital = float(wallet.get("capital", CAPITAL_PER_ASSET))
    balance = float(wallet.get("balance", capital))
    realized_pnl = float(wallet.get("realized_pnl", 0.0))
    pos = wallet.get("position")

    # साधा paper-trend उदाहरण: आधीच्या किंमतीशी तुलना (इथे तुमचा G-Trend 50 close history लॉजिक जोडा)
    prev_price = wallet.get("last_price")
    trend = "FLAT"
    if prev_price is not None and prev_price > 0:
        if price > prev_price * 1.001:
            trend = "UP"
        elif price < prev_price * 0.999:
            trend = "DOWN"

    # उदाहरण: UP वर entry, DOWN वर exit (फक्त paper test साठी)
    if pos is None and trend == "UP":
        qty = (balance * 0.25) / price
        pos = {"side": "LONG", "entry_price": price, "qty": round(qty, 6)}
    elif pos is not None and trend == "DOWN":
        pnl = (price - float(pos["entry_price"])) * float(pos["qty"])
        realized_pnl += pnl
        balance += pnl
        pos = None

    wallet.update({
        "capital": capital,
        "balance": round(balance, 2),
        "realized_pnl": round(realized_pnl, 2),
        "position": pos,
        "last_price": price,
        "trend": trend,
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
            }
        if sym in prices:
            step_asset(wallets[sym], prices[sym])

    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)

    print("Updated:", state["updated_at"])


if __name__ == "__main__":
    main()
