#!/usr/bin/env python3
"""Telegram crypto price alert bot.

- Step alerts: /watch BTC 500  -> alert every time BTC moves 500 up/down
  from the last alert price.
- Level alerts: /alert ETH 1605 -> one-time alert when ETH reaches 1605
  (direction decided automatically from the current price).
- Any coin: symbol is resolved through CoinGecko search (cached).

Token comes only from the TELEGRAM_BOT_TOKEN environment variable.
State is kept per chat in alerts.json (atomic writes).
"""

import json
import logging
import os
import tempfile
import urllib.parse
import urllib.request

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
)

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO
)
log = logging.getLogger("price-alert-bot")

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
OWNER_CHAT_ID = os.environ.get("OWNER_CHAT_ID", "").strip()
STATE_FILE = os.environ.get("STATE_FILE", "alerts.json")
POLL_SECONDS = 60

COINGECKO = "https://api.coingecko.com/api/v3"

# Common symbols hardcoded so they work even if search is rate-limited.
KNOWN_IDS = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "BNB": "binancecoin",
    "SOL": "solana",
    "XRP": "ripple",
    "DOGE": "dogecoin",
    "ADA": "cardano",
    "TRX": "tron",
    "LINK": "chainlink",
    "DOT": "polkadot",
    "MATIC": "matic-network",
    "POL": "polygon-ecosystem-token",
    "LTC": "litecoin",
    "AVAX": "avalanche-2",
    "SHIB": "shiba-inu",
    "PEPE": "pepe",
    "TON": "the-open-network",
    "NEAR": "near",
    "UNI": "uniswap",
    "ATOM": "cosmos",
    "XLM": "stellar",
    "ETC": "ethereum-classic",
    "FIL": "filecoin",
    "APT": "aptos",
    "ARB": "arbitrum",
    "OP": "optimism",
    "INJ": "injective-protocol",
    "SUI": "sui",
    "USDT": "tether",
    "USDC": "usd-coin",
}

_symbol_cache = dict(KNOWN_IDS)


# ---------------------------------------------------------------- prices

def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "price-alert-bot/1.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def resolve_symbol(symbol):
    """Return CoinGecko id for a symbol like BTC, or None if not found."""
    symbol = symbol.upper().strip()
    if symbol in _symbol_cache:
        return _symbol_cache[symbol]
    try:
        data = _get_json(f"{COINGECKO}/search?query={urllib.parse.quote(symbol)}")
    except Exception as exc:  # network / rate limit
        log.warning("search failed for %s: %s", symbol, exc)
        return None
    for coin in data.get("coins", []):
        if coin.get("symbol", "").upper() == symbol:
            _symbol_cache[symbol] = coin["id"]
            return coin["id"]
    return None


def fetch_prices(coin_ids):
    """Return {coin_id: usd_price} for the given CoinGecko ids."""
    if not coin_ids:
        return {}
    ids = ",".join(sorted(set(coin_ids)))
    try:
        data = _get_json(f"{COINGECKO}/simple/price?ids={ids}&vs_currencies=usd")
    except Exception as exc:
        log.warning("price fetch failed: %s", exc)
        return {}
    return {cid: v["usd"] for cid, v in data.items() if isinstance(v, dict) and "usd" in v}


def fetch_price(symbol):
    cid = resolve_symbol(symbol)
    if not cid:
        return None
    return fetch_prices([cid]).get(cid)


# ---------------------------------------------------------------- state

def load_state():
    """State shape: {chat_id_str: {"steps": {SYM: {"step": x, "base": p}},
    "levels": [{"symbol": SYM, "price": p, "direction": "up"|"down"}]}}"""
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception as exc:
            log.warning("state load failed, starting fresh: %s", exc)
            return {}
    state = {}
    if OWNER_CHAT_ID:
        # Preload owner's defaults only on first run (no state file yet).
        state[str(OWNER_CHAT_ID)] = {
            "steps": {
                "BTC": {"step": 500.0, "base": None},
                "ETH": {"step": 25.0, "base": None},
            },
            "levels": [
                {"symbol": "ETH", "price": 1605.0, "direction": None},
            ],
        }
    return state


def save_state(state):
    directory = os.path.dirname(os.path.abspath(STATE_FILE))
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2)
        os.replace(tmp, STATE_FILE)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


STATE = load_state()


def chat_state(chat_id):
    return STATE.setdefault(str(chat_id), {"steps": {}, "levels": []})


# ---------------------------------------------------------------- logic
# Pure functions, unit-tested offline.

def step_trigger(base, step, price):
    """Return ('up'|'down', new_base) if price moved >= step from base."""
    if base is None or step <= 0:
        return None
    diff = price - base
    if diff >= step:
        steps = int(diff // step)
        return ("up", base + steps * step)
    if diff <= -step:
        steps = int((-diff) // step)
        return ("down", base - steps * step)
    return None


def level_direction(current, target):
    """Direction a level alert must travel to fire."""
    return "up" if target >= current else "down"


def level_trigger(direction, target, price):
    if direction == "up":
        return price >= target
    if direction == "down":
        return price <= target
    return False


def fmt(price):
    if price >= 100:
        return f"{price:,.2f}"
    if price >= 1:
        return f"{price:,.4f}"
    return f"{price:,.8f}".rstrip("0").rstrip(".")


# ---------------------------------------------------------------- commands

HELP = (
    "Price Alert Bot\n\n"
    "Step alert (barle/komle bar bar alert):\n"
    "/watch BTC 500 — BTC 500 barle ba komle alert\n"
    "/watch ETH 25 — ETH 25 barle ba komle alert\n"
    "/watch SOL 5 — jekono coin, jekono step\n\n"
    "Level alert (ekbar, oi price-e gele):\n"
    "/alert ETH 1605 — ETH 1605 gele alert\n"
    "/alert BTC 100000\n\n"
    "Aro command:\n"
    "/price ETH — ekhonkar price\n"
    "/alerts — tomar sob alert list\n"
    "/stop ETH — ETH-er sob alert bondho\n"
    "/stopall — sob alert bondho"
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(HELP)


async def watch(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if len(context.args) != 2:
        await update.message.reply_text("Use: /watch BTC 500")
        return
    symbol = context.args[0].upper()
    try:
        step = float(context.args[1])
        assert step > 0
    except (ValueError, AssertionError):
        await update.message.reply_text("Step number hote hobe. Jemon: /watch BTC 500")
        return
    price = fetch_price(symbol)
    if price is None:
        await update.message.reply_text(
            f"{symbol} coin khuje pelam na. Symbol thik ache kina dekho."
        )
        return
    chat_state(chat_id)["steps"][symbol] = {"step": step, "base": price}
    save_state(STATE)
    await update.message.reply_text(
        f"Set holo: {symbol} ekhon {fmt(price)}. "
        f"{fmt(step)} barle ba komle alert dibo."
    )


async def alert(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if len(context.args) != 2:
        await update.message.reply_text("Use: /alert ETH 1605")
        return
    symbol = context.args[0].upper()
    try:
        target = float(context.args[1])
        assert target > 0
    except (ValueError, AssertionError):
        await update.message.reply_text("Price number hote hobe. Jemon: /alert ETH 1605")
        return
    price = fetch_price(symbol)
    if price is None:
        await update.message.reply_text(
            f"{symbol} coin khuje pelam na. Symbol thik ache kina dekho."
        )
        return
    direction = level_direction(price, target)
    chat_state(chat_id)["levels"].append(
        {"symbol": symbol, "price": target, "direction": direction}
    )
    save_state(STATE)
    word = "uthle" if direction == "up" else "namle"
    await update.message.reply_text(
        f"Set holo: {symbol} ekhon {fmt(price)}. {fmt(target)} {word} alert dibo."
    )


async def price_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) != 1:
        await update.message.reply_text("Use: /price ETH")
        return
    symbol = context.args[0].upper()
    price = fetch_price(symbol)
    if price is None:
        await update.message.reply_text(f"{symbol} coin khuje pelam na.")
        return
    await update.message.reply_text(f"{symbol}: {fmt(price)} USD")


async def alerts_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    st = chat_state(update.effective_chat.id)
    lines = []
    for symbol, cfg in sorted(st["steps"].items()):
        base = fmt(cfg["base"]) if cfg.get("base") is not None else "?"
        lines.append(f"Step: {symbol} proti {fmt(cfg['step'])} (base {base})")
    for lv in st["levels"]:
        lines.append(f"Level: {lv['symbol']} {fmt(lv['price'])}")
    await update.message.reply_text(
        "\n".join(lines) if lines else "Kono alert set nai. /watch BTC 500 diye shuru koro."
    )


async def stop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if len(context.args) != 1:
        await update.message.reply_text("Use: /stop ETH")
        return
    symbol = context.args[0].upper()
    st = chat_state(update.effective_chat.id)
    removed = st["steps"].pop(symbol, None) is not None
    before = len(st["levels"])
    st["levels"] = [lv for lv in st["levels"] if lv["symbol"] != symbol]
    removed = removed or len(st["levels"]) != before
    save_state(STATE)
    await update.message.reply_text(
        f"{symbol}-er alert bondho holo." if removed else f"{symbol}-er kono alert chilo na."
    )


async def stopall(update: Update, context: ContextTypes.DEFAULT_TYPE):
    STATE[str(update.effective_chat.id)] = {"steps": {}, "levels": []}
    save_state(STATE)
    await update.message.reply_text("Sob alert bondho holo.")


# ---------------------------------------------------------------- polling

async def poll(context: ContextTypes.DEFAULT_TYPE):
    symbols = set()
    for st in STATE.values():
        symbols.update(st.get("steps", {}).keys())
        symbols.update(lv["symbol"] for lv in st.get("levels", []))
    if not symbols:
        return
    id_by_symbol = {}
    for symbol in symbols:
        cid = resolve_symbol(symbol)
        if cid:
            id_by_symbol[symbol] = cid
    prices = fetch_prices(list(id_by_symbol.values()))
    price_by_symbol = {
        sym: prices[cid] for sym, cid in id_by_symbol.items() if cid in prices
    }
    if not price_by_symbol:
        return

    changed = False
    for chat_id, st in list(STATE.items()):
        for symbol, cfg in list(st.get("steps", {}).items()):
            price = price_by_symbol.get(symbol)
            if price is None:
                continue
            if cfg.get("base") is None:
                cfg["base"] = price
                changed = True
                continue
            hit = step_trigger(cfg["base"], cfg["step"], price)
            if hit:
                direction, new_base = hit
                old_base = cfg["base"]
                cfg["base"] = new_base
                changed = True
                arrow = "⬆️" if direction == "up" else "⬇️"
                word = "bereche" if direction == "up" else "komeche"
                await context.bot.send_message(
                    chat_id=int(chat_id),
                    text=(
                        f"{arrow} {symbol} {word}! Ekhon {fmt(price)} USD "
                        f"(age chilo {fmt(old_base)}, step {fmt(cfg['step'])})"
                    ),
                )
        remaining = []
        for lv in st.get("levels", []):
            price = price_by_symbol.get(lv["symbol"])
            if price is None:
                remaining.append(lv)
                continue
            if lv.get("direction") is None:
                lv["direction"] = level_direction(price, lv["price"])
                changed = True
            if level_trigger(lv["direction"], lv["price"], price):
                changed = True
                await context.bot.send_message(
                    chat_id=int(chat_id),
                    text=(
                        f"🔔 {lv['symbol']} {fmt(lv['price'])} cross koreche! "
                        f"Ekhon {fmt(price)} USD"
                    ),
                )
            else:
                remaining.append(lv)
        st["levels"] = remaining
    if changed:
        save_state(STATE)


def main():
    if not TELEGRAM_TOKEN:
        raise SystemExit("TELEGRAM_BOT_TOKEN environment variable set nai.")
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("watch", watch))
    app.add_handler(CommandHandler("alert", alert))
    app.add_handler(CommandHandler("price", price_cmd))
    app.add_handler(CommandHandler("alerts", alerts_cmd))
    app.add_handler(CommandHandler("stop", stop))
    app.add_handler(CommandHandler("stopall", stopall))
    app.job_queue.run_repeating(poll, interval=POLL_SECONDS, first=5)
    log.info("Price alert bot starting, poll every %ss", POLL_SECONDS)
    app.run_polling()


if __name__ == "__main__":
    main()
