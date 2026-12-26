#!/usr/bin/env python3
"""One-shot crypto price alert check for GitHub Actions.

Reads config.json + state.json beside this file, fetches CoinGecko prices,
sends Telegram alerts, and writes updated state.json. Run by cron every
5 minutes from .github/workflows/price-alert.yml; state.json is committed
back by the workflow so bases / fired levels survive between runs.

Config shape:
  {"chat_id": 5169944492,
   "step_alerts":  [{"symbol": "BTC", "step": 500},
                    {"symbol": "ETH", "step": 25}],
   "level_alerts": [{"symbol": "ETH", "price": 1605}]}

State shape:
  {"bases": {"BTC:500": 97000.0},
   "level_initial": {"ETH:1605": 1588.0},
   "fired_levels": ["ETH:1605"]}

Token comes only from the TELEGRAM_BOT_TOKEN environment variable
(GitHub Actions secret). OWNER_CHAT_ID env, if set, overrides chat_id.
"""

import json
import math
import os
import sys
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.environ.get("CONFIG_FILE", os.path.join(BASE_DIR, "config.json"))
STATE_FILE = os.environ.get("STATE_FILE", os.path.join(BASE_DIR, "state.json"))
COINGECKO = "https://api.coingecko.com/api/v3"

KNOWN_IDS = {
    "BTC": "bitcoin", "ETH": "ethereum", "BNB": "binancecoin",
    "SOL": "solana", "XRP": "ripple", "DOGE": "dogecoin",
    "ADA": "cardano", "TRX": "tron", "LINK": "chainlink",
    "DOT": "polkadot", "MATIC": "matic-network",
    "POL": "polygon-ecosystem-token", "LTC": "litecoin",
    "AVAX": "avalanche-2", "SHIB": "shiba-inu", "PEPE": "pepe",
    "TON": "the-open-network", "NEAR": "near", "UNI": "uniswap",
    "ATOM": "cosmos", "XLM": "stellar", "ETC": "ethereum-classic",
    "FIL": "filecoin", "APT": "aptos", "ARB": "arbitrum",
    "OP": "optimism", "INJ": "injective-protocol", "SUI": "sui",
    "USDT": "tether", "USDC": "usd-coin",
}
_symbol_cache = dict(KNOWN_IDS)


def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "price-alert-bot/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def resolve_symbol(symbol):
    symbol = symbol.upper().strip()
    if symbol in _symbol_cache:
        return _symbol_cache[symbol]
    try:
        data = _get_json(f"{COINGECKO}/search?query={urllib.parse.quote(symbol)}")
    except Exception as exc:
        print(f"search failed for {symbol}: {exc}", file=sys.stderr)
        return None
    for coin in data.get("coins", []):
        if coin.get("symbol", "").upper() == symbol:
            _symbol_cache[symbol] = coin["id"]
            return coin["id"]
    return None


def fetch_prices(symbols):
    """Return {SYMBOL: usd_price} for the given symbols."""
    id_by_symbol = {}
    for sym in symbols:
        cid = resolve_symbol(sym)
        if cid:
            id_by_symbol[sym.upper()] = cid
        else:
            print(f"coin khuje pelam na: {sym}", file=sys.stderr)
    if not id_by_symbol:
        return {}
    ids = ",".join(sorted(set(id_by_symbol.values())))
    try:
        data = _get_json(f"{COINGECKO}/simple/price?ids={ids}&vs_currencies=usd")
    except Exception as exc:
        print(f"price fetch failed: {exc}", file=sys.stderr)
        return {}
    prices = {}
    for sym, cid in id_by_symbol.items():
        entry = data.get(cid)
        if isinstance(entry, dict) and "usd" in entry:
            prices[sym] = float(entry["usd"])
    return prices


def fmt(price):
    return f"{price:,.2f}" if abs(price) >= 1 else f"{price:.6f}".rstrip("0")


def process(config, state, prices):
    """Apply alert rules. Returns list of alert message strings.

    Mutates state in place (bases, level_initial, fired_levels).
    """
    messages = []
    bases = state.setdefault("bases", {})
    level_initial = state.setdefault("level_initial", {})
    fired = state.setdefault("fired_levels", [])

    for alert in config.get("step_alerts", []):
        symbol = str(alert["symbol"]).upper()
        step = float(alert["step"])
        price = prices.get(symbol)
        if price is None or step <= 0:
            continue
        key = f"{symbol}:{step:g}"
        if key not in bases:
            bases[key] = price  # first run: set base, no alert
            continue
        base = float(bases[key])
        diff = price - base
        steps = int(math.floor(abs(diff) / step))
        if steps >= 1:
            direction = "bereche" if diff > 0 else "komeche"
            arrow = "📈" if diff > 0 else "📉"
            messages.append(
                f"{arrow} {symbol} {fmt(step * steps)} {direction}!\n"
                f"Price ekhon: ${fmt(price)} (base chilo ${fmt(base)})"
            )
            bases[key] = base + (steps * step if diff > 0 else -steps * step)

    for alert in config.get("level_alerts", []):
        symbol = str(alert["symbol"]).upper()
        target = float(alert["price"])
        price = prices.get(symbol)
        if price is None:
            continue
        key = f"{symbol}:{target:g}"
        if key in fired:
            continue
        if key not in level_initial:
            level_initial[key] = price  # remember where we started
            if price == target:
                fired.append(key)
                messages.append(f"🎯 {symbol} ${fmt(target)} te poucheche!\nPrice ekhon: ${fmt(price)}")
            continue
        initial = float(level_initial[key])
        crossed = (initial < target <= price) or (initial > target >= price)
        if crossed:
            fired.append(key)
            messages.append(
                f"🎯 {symbol} ${fmt(target)} cross koreche!\nPrice ekhon: ${fmt(price)}"
            )
    return messages


def send_telegram(token, chat_id, text):
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        result = json.loads(resp.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError(f"Telegram send failed: {result}")


def load_json(path, default):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    return default


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, STATE_FILE)


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("TELEGRAM_BOT_TOKEN env set nai", file=sys.stderr)
        return 1
    config = load_json(CONFIG_FILE, {})
    chat_id = os.environ.get("OWNER_CHAT_ID", "").strip() or config.get("chat_id")
    if not chat_id:
        print("chat_id nai (config.json ba OWNER_CHAT_ID)", file=sys.stderr)
        return 1
    state = load_json(STATE_FILE, {})
    symbols = {str(a["symbol"]).upper() for a in config.get("step_alerts", [])}
    symbols |= {str(a["symbol"]).upper() for a in config.get("level_alerts", [])}
    prices = fetch_prices(sorted(symbols))
    print(f"prices: {prices}")
    messages = process(config, state, prices)
    for text in messages:
        send_telegram(token, chat_id, text)
        print(f"alert pathano hoise: {text.splitlines()[0]}")
    save_state(state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
