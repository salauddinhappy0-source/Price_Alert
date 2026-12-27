import asyncio, base64, io, json, os, urllib.parse, urllib.request
from telegram import ReplyKeyboardMarkup, Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
OWNER = os.environ.get("OWNER_CHAT_ID", "")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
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

def ai_reply(text, image=None):
    if not GEMINI_KEY: return None
    parts = [{"text": "Tumi Ultimate AI, ekjon misti meye bondhu. User je bhashay likhbe sei bhashay chhoto kore sundor uttor dao. Gali dile raag na kore misti kore bolo.\nUser: " + text}]
    if image:
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(image).decode()}})
    body = json.dumps({"contents": [{"parts": parts}]}).encode()
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "x-goog-api-key": GEMINI_KEY})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read())
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception:
        return None

async def send_ai(u,c,text,image=None):
    reply = await asyncio.to_thread(ai_reply, text, image)
    if not reply:
        return await u.message.reply_text("AI ekhon kaj korche na, pore try koro.", reply_markup=KB)
    await u.message.reply_text(reply, reply_markup=KB)
    try:
        from gtts import gTTS
        lang = "bn" if any("\u0980" <= ch <= "\u09ff" for ch in reply) else "en"
        buf = io.BytesIO()
        await asyncio.to_thread(lambda: gTTS(reply[:300], lang=lang).write_to_fp(buf))
        buf.seek(0)
        await u.message.reply_voice(buf)
    except Exception:
        pass

async def photo(u,c):
    f = await u.message.photo[-1].get_file()
    img = bytes(await f.download_as_bytearray())
    await send_ai(u,c,u.message.caption or "Ei chhobi te ki ache bolo",img)
async def is_admin(u,c):
    if u.effective_chat.type == "private": return True
    try:
        m = await c.bot.get_chat_member(u.effective_chat.id, u.effective_user.id)
        return m.status in ("administrator", "creator")
    except Exception:
        return False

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
    st(u.effective_chat.id)["levels"].append({"symbol":sym,"price":target,"direction":d}); save()
    word = "uthle"
    if d == "down": word = "namle"
    await u.message.reply_text(f"Set holo: {sym} ekhon {fmt(p)}. {fmt(target)} {word} alert dibo.", reply_markup=KB)

async def price_cmd(u,c):
    if len(c.args) != 1: return await u.message.reply_text("Use: /price ETH", reply_markup=KB)
    sym = c.args[0].upper(); p = price(sym)
    await u.message.reply_text(f"{sym}: {fmt(p)} USD" if p is not None else f"{sym} coin khuje pelam na.", reply_markup=KB)

async def alerts_cmd(u,c):
    s = st(u.effective_chat.id); lines = []
    for sym,cfg in sorted(s["steps"].items()):
        lines.append(f"Step: {sym} proti {fmt(cfg['step'])} (base {fmt(cfg['base']) if cfg.get('base') else '?'})")
    for lv in s["levels"]: lines.append(f"Level: {lv['symbol']} {fmt(lv['price'])}")
    await u.message.reply_text("\n".join(lines) if lines else "Kono alert set nai.", reply_markup=KB)

async def stop(u,c):
    if not await is_admin(u,c):
        return await u.message.reply_text("Group-e shudhu admin alert stop korte parbe.", reply_markup=KB)
    if len(c.args) != 1: return await u.message.reply_text("Use: /stop ETH", reply_markup=KB)
    sym = c.args[0].upper(); s = st(u.effective_chat.id)
    removed = s["steps"].pop(sym,None) is not None
    before = len(s["levels"]); s["levels"] = [x for x in s["levels"] if x["symbol"] != sym]
    save()
    await u.message.reply_text(f"{sym}-er alert bondho holo." if removed or len(s["levels"]) != before else f"{sym}-er kono alert chilo na.", reply_markup=KB)

async def stopall(u,c):
    if not await is_admin(u,c):
        return await u.message.reply_text("Group-e shudhu admin alert stop korte parbe.", reply_markup=KB)
    STATE[str(u.effective_chat.id)] = {"steps":{},"levels":[]}; save()
    await u.message.reply_text("Sob alert bondho holo.", reply_markup=KB)
async def buttons(u,c):
    text = (u.message.text or "").strip()
    if "মহেশপুরের মেয়েদের রেট" in text or "মহেশপুরের মেয়েদের রেট" in text:
        return await u.message.reply_text("সাদিক রে 🖕", reply_markup=KB)
    pending = c.user_data.pop("pending", None)
    if text == "📈 Step Alert":
        c.user_data["pending"] = "watch_coin"
        return await u.message.reply_text("Kon coin? Jemon: BTC ba Bitcoin", reply_markup=KB)
    if text == "🔔 Level Alert":
        c.user_data["pending"] = "alert_coin"
        return await u.message.reply_text("Kon coin? Jemon: ETH ba Ethereum", reply_markup=KB)
    if text == "💲 Price":
        c.user_data["pending"] = "price"
        return await u.message.reply_text("Coin likho. Jemon: ETH", reply_markup=KB)
    if text == "📋 My Alerts": return await alerts_cmd(u,c)
    if text == "🛑 Stop Coin":
        c.user_data["pending"] = "stop"
        return await u.message.reply_text("Kon coin bondho korba? Jemon: ETH", reply_markup=KB)
    if text == "❌ Stop All": return await stopall(u,c)
    if pending in ("watch_coin","alert_coin"):
        c.user_data["coin"] = text
        c.user_data["pending"] = "watch_step" if pending == "watch_coin" else "alert_price"
        msg = "Koto barle/komle alert dibo? Jemon: 500" if pending == "watch_coin" else "Koto price-e gele alert dibo? Jemon: 1605"
        return await u.message.reply_text(msg, reply_markup=KB)
    if pending in ("watch_step","alert_price"):
        c.args = [c.user_data.pop("coin",""), text]
        return await (watch if pending == "watch_step" else alert)(u,c)
    if pending in ("price","stop"):
        c.args = text.split()
        return await (price_cmd if pending == "price" else stop)(u,c)
    if u.effective_chat.type != "private":
        me = await c.bot.get_me()
        mentioned = ("@" + me.username) in text
        replied = u.message.reply_to_message and u.message.reply_to_message.from_user and u.message.reply_to_message.from_user.id == me.id
        if not (mentioned or replied): return
        text = text.replace("@" + me.username, "").strip()
    await send_ai(u,c,text)

async def poll(c):
    symbols = set()
    for s in STATE.values():
        symbols.update(s.get("steps",{}).keys())
        symbols.update(x["symbol"] for x in s.get("levels",[]))
    if not symbols: return
    now = prices(symbols)
    if not now: return
    changed = False
    for chat,s in list(STATE.items()):
        for sym,cfg in list(s.get("steps",{}).items()):
            p = now.get(sym)
            if p is None: continue
            if cfg.get("base") is None:
                cfg["base"] = p; changed = True; continue
            diff = p - cfg["base"]
            if abs(diff) >= cfg["step"]:
                steps = int(abs(diff) // cfg["step"])
                old = cfg["base"]
                cfg["base"] = old + steps*cfg["step"] if diff > 0 else old - steps*cfg["step"]
                changed = True
                await c.bot.send_message(int(chat), f"{'⬆️' if diff>0 else '⬇️'} {sym} {'bereche' if diff>0 else 'komeche'}! Ekhon {fmt(p)} USD (age chilo {fmt(old)}, step {fmt(cfg['step'])})")
        keep = []
        for lv in s.get("levels",[]):
            p = now.get(lv["symbol"])
            if p is None: keep.append(lv); continue
            if lv.get("direction") is None:
                lv["direction"] = "up" if lv["price"] >= p else "down"; changed = True
            hit = p >= lv["price"] if lv["direction"] == "up" else p <= lv["price"]
            if hit:
                changed = True
                await c.bot.send_message(int(chat), f"🔔 {lv['symbol']} {fmt(lv['price'])} cross koreche! Ekhon {fmt(p)} USD")
            else: keep.append(lv)
        s["levels"] = keep
    if changed: save()

def main():
    app = Application.builder().token(TOKEN).build()
    for name,fn in [("start",start),("watch",watch),("alert",alert),("price",price_cmd),("alerts",alerts_cmd),("stop",stop),("stopall",stopall)]:
        app.add_handler(CommandHandler(name,fn))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, buttons))
    app.add_handler(MessageHandler(filters.PHOTO, photo))
    app.job_queue.run_repeating(poll, interval=60, first=5)
    app.run_polling()

if __name__ == "__main__":
    main()