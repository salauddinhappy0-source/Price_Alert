import json, os, urllib.parse, urllib.request
from telegram import ReplyKeyboardMarkup, Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
OWNER = os.environ.get("OWNER_CHAT_ID", "")
STATE_FILE = "alerts.json"
KNOWN = {"BTC":"bitcoin","ETH":"ethereum","BNB":"binancecoin","SOL":"solana","XRP":"ripple","DOGE":"dogecoin","ADA":"cardano","TRX":"tron","LINK":"chainlink","DOT":"polkadot","LTC":"litecoin","AVAX":"avalanche-2","SHIB":"shiba-inu","PEPE":"pepe","TON":"the-open-network","NEAR":"near","UNI":"uniswap","ATOM":"cosmos","XLM":"stellar","ETC":"ethereum-classic","FIL":"filecoin","APT":"aptos","ARB":"arbitrum","OP":"optimism","INJ":"injective-protocol","SUI":"sui"}
CACHE = dict(KNOWN)
KB = ReplyKeyboardMarkup([["📈 Step Alert","🔔 Level Alert"],["💲 Price","📋 My Alerts"],["🛑 Stop Coin","❌ Stop All"]], resize_keyboard=True)

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent":"price-alert-bot"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())

def resolve(sym):
    sym = sym.upper().strip()
    if sym in CACHE: return CACHE[sym]
    try: data = get("https://api.coingecko.com/api/v3/search?query=" + urllib.parse.quote(sym))
    except Exception: return None
    for c in data.get("coins", []):
        if c.get("symbol","").upper() == sym or c.get("name","").upper() == sym:
            CACHE[sym] = c["id"]; return c["id"]
    return None

def prices(symbols):
    ids = {}
    for s in symbols:
        cid = resolve(s)
        if cid: ids[s] = cid
    if not ids: return {}
    try: data = get("https://api.coingecko.com/api/v3/simple/price?ids=" + ",".join(set(ids.values())) + "&vs_currencies=usd")
    except Exception: return {}
    return {s: data[c]["usd"] for s,c in ids.items() if c in data}

def price(sym):
    return prices([sym.upper()]).get(sym.upper())

def fmt(p):
    return f"{p:,.2f}" if p >= 100 else f"{p:,.4f}" if p >= 1 else f"{p:,.8f}".rstrip("0").rstrip(".")

def load():
    if os.path.exists(STATE_FILE):
        try: return json.load(open(STATE_FILE))
        except Exception: return {}
    if OWNER:
        return {str(OWNER): {"steps":{"BTC":{"step":500.0,"base":None},"ETH":{"step":25.0,"base":None}},"levels":[{"symbol":"ETH","price":1605.0,"direction":None}]}}
    return {}

STATE = load()
def save(): json.dump(STATE, open(STATE_FILE,"w"), indent=2)
def st(chat): return STATE.setdefault(str(chat), {"steps":{},"levels":[]})

async def start(u,c):
    await u.message.reply_text("Price Alert Bot\nNicher button theke option select koro.", reply_markup=KB)

async def watch(u,c):
    if len(c.args) != 2: return await u.message.reply_text("Use: /watch BTC 500", reply_markup=KB)
    sym = c.args[0].upper()
    try: step = float(c.args[1]); assert step > 0
    except Exception: return await u.message.reply_text("Step number hote hobe.", reply_markup=KB)
    p = price(sym)
    if p is None: return await u.message.reply_text(f"{sym} coin khuje pelam na.", reply_markup=KB)
    st(u.effective_chat.id)["steps"][sym] = {"step":step,"base":p}; save()
    await u.message.reply_text(f"Set holo: {sym} ekhon {fmt(p)}. {fmt(step)} barle ba komle alert dibo.", reply_markup=KB)

async def alert(u,c):
    if len(c.args) != 2: return await u.message.reply_text("Use: /alert ETH 1605", reply_markup=KB)
    sym = c.args[0].upper()
    try: target = float(c.args[1]); assert target > 0
    except Exception: return await u.message.reply_text("Price number hote hobe.", reply_markup=KB)
    p = price(sym)
    if p is None: return await u.message.reply_text(f"{sym} coin khuje pelam na.", reply_markup=KB)
    d = "up"
    if target < p: d = "down"
    st(u.effective_chat.id)