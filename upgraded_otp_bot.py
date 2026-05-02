# FINAL UPGRADED OTP BOT
# Features:
# - Single bot (no group forwarding)
# - Country-only selection (auto-pick best range)
# - Admin panel (multi-admin)
# - Credit system (deduct per number)
# - Services/Countries/Ranges management (add/delete)
# - Broadcast
# - Watermark
# - Force join (optional)
# - Auto-detect range suggestions from console logs (SAFE mode: admin confirm)

import telebot
from telebot.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
import requests, json, time, threading, os, uuid, re
from collections import defaultdict

# ================== CONFIG ==================
TOKEN = "8159300612:AAFvWSy0QkNdLJJ4xyJKSihfMx059oxcHsQ"
ADMIN_IDS = [7430014980]  # add more admin IDs if needed
BASE_URL = "http://185.190.142.81"
API_KEY = "nxa_d5477b2fa66c9d58b8f3aa5b02f05f44ca547163"

CREDIT_PER_NUMBER = 1  # cost per number

DATA_FILE = "data.json"
# ===========================================

bot = telebot.TeleBot(TOKEN)
active_polls = {}
user_states = {}  # temp states for admin flows
pending_suggestions = {}  # suggestion_id -> payload

# ---------------- DATA ----------------
def load_data():
    if not os.path.exists(DATA_FILE):
        d = {
            "users": {},  # user_id -> {"credit": 0}
            "services": {},  # sid -> {"name": str, "countries": {cid: {"name": str, "ranges": {rid: str}}}}
            "watermark": "VIP BOT",
            "force_join_enabled": False,
            "force_join_channels": []  # list of t.me links
        }
        save_data(d)
        return d
    try:
        with open(DATA_FILE, "r") as f:
            return json.load(f)
    except:
        return {"users": {}, "services": {}, "watermark": "VIP BOT", "force_join_enabled": False, "force_join_channels": []}

def save_data(d):
    with open(DATA_FILE, "w") as f:
        json.dump(d, f, indent=2)

def ensure_user(uid):
    d = load_data()
    if str(uid) not in d["users"]:
        d["users"][str(uid)] = {"credit": 0}
        save_data(d)

def add_credit(uid, amount):
    d = load_data()
    ensure_user(uid)
    d["users"][str(uid)]["credit"] += int(amount)
    save_data(d)

def deduct_credit(uid, amount):
    d = load_data()
    ensure_user(uid)
    if d["users"][str(uid)]["credit"] >= amount:
        d["users"][str(uid)]["credit"] -= amount
        save_data(d)
        return True
    return False

def get_credit(uid):
    d = load_data()
    ensure_user(uid)
    return d["users"][str(uid)]["credit"]

def is_admin(uid):
    return uid in ADMIN_IDS

# ---------------- FORCE JOIN ----------------
def extract_username(link):
    if "t.me/" in link:
        part = link.split("t.me/")[1]
        username = part.split("/")[0].split("?")[0]
        if not username.startswith("@"): username = "@" + username
        return username
    return None

def check_force_join(uid):
    d = load_data()
    if not d.get("force_join_enabled"):
        return True
    for link in d.get("force_join_channels", []):
        username = extract_username(link)
        if not username:
            continue
        try:
            m = bot.get_chat_member(username, uid)
            if m.status not in ["member", "administrator", "creator"]:
                return False
        except:
            return False
    return True

def force_join_markup():
    d = load_data()
    kb = InlineKeyboardMarkup()
    for link in d.get("force_join_channels", []):
        kb.add(InlineKeyboardButton("📢 Join Channel", url=link))
    kb.add(InlineKeyboardButton("✅ Joined", callback_data="check_join"))
    return kb

# ---------------- MENU ----------------
def main_menu(uid):
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(KeyboardButton("📱 GET NUMBER"))
    if is_admin(uid):
        kb.add(KeyboardButton("⚙️ ADMIN PANEL"))
    return kb

# ---------------- START ----------------
@bot.message_handler(commands=['start'])
def start(m):
    uid = m.from_user.id
    ensure_user(uid)
    if not check_force_join(uid):
        bot.send_message(m.chat.id, "🔒 Please join required channels", reply_markup=force_join_markup())
        return
    bot.send_message(m.chat.id, f"👋 Welcome!\n💰 Balance: {get_credit(uid)}", reply_markup=main_menu(uid))

# ---------------- TEXT ----------------
@bot.message_handler(func=lambda m: True)
def handle_text(m):
    uid = m.from_user.id
    txt = m.text

    if not check_force_join(uid):
        bot.send_message(m.chat.id, "🔒 Please join required channels", reply_markup=force_join_markup())
        return

    if txt == "📱 GET NUMBER":
        show_services(m.chat.id)

    elif txt == "⚙️ ADMIN PANEL" and is_admin(uid):
        admin_panel(m.chat.id)

# ---------------- USER FLOW ----------------
def show_services(chat):
    d = load_data()
    kb = InlineKeyboardMarkup()
    for sid, s in d["services"].items():
        # only show services that have at least one range
        has_ranges = any(len(cnt.get("ranges", {})) > 0 for cnt in s.get("countries", {}).values())
        if has_ranges:
            kb.add(InlineKeyboardButton(s["name"], callback_data=f"s|{sid}"))
    if not kb.keyboard:
        bot.send_message(chat, "❌ No services configured yet.")
        return
    bot.send_message(chat, "Select Service:", reply_markup=kb)

def show_countries(chat, sid):
    d = load_data()
    kb = InlineKeyboardMarkup()
    for cid, c in d["services"][sid]["countries"].items():
        if len(c.get("ranges", {})) > 0:
            kb.add(InlineKeyboardButton(c["name"], callback_data=f"c|{sid}|{cid}"))
    if not kb.keyboard:
        bot.send_message(chat, "❌ No country/range available.")
        return
    bot.send_message(chat, "🌍 Select Country:", reply_markup=kb)

def pick_best_range(ranges_dict):
    # simple strategy: pick first; can be upgraded with traffic metrics
    if not ranges_dict:
        return None
    # pick deterministic first
    for v in ranges_dict.values():
        return v
    return None

# ---------------- CALLBACK ----------------
@bot.callback_query_handler(func=lambda c: True)
def callback(c):
    try:
        bot.answer_callback_query(c.id)
    except:
        pass

    data = c.data.split("|")
    uid = c.from_user.id
    chat = c.message.chat.id
    msg_id = c.message.message_id

    # force join check action
    if c.data == "check_join":
        if check_force_join(uid):
            bot.send_message(chat, "✅ Access granted", reply_markup=main_menu(uid))
        else:
            bot.send_message(chat, "❌ Please join channels first", reply_markup=force_join_markup())
        return

    # admin guards
    if (c.data.startswith("adm_") or c.data in [
        "add_srv","list_srv","del_srv_menu","add_cnt","add_rng",
        "broadcast","watermark","add_credit","view_users","toggle_fj","add_fjc","del_fjc_menu",
        "auto_detect"
    ]) and not is_admin(uid):
        return

    # ----- USER FLOW -----
    if data[0] == "s":
        show_countries(chat, data[1])

    elif data[0] == "c":
        sid, cid = data[1], data[2]
        d = load_data()
        ranges = d["services"][sid]["countries"][cid]["ranges"]
        if not ranges:
            bot.send_message(chat, "❌ No number available")
            return

        # credit check
        if get_credit(uid) < CREDIT_PER_NUMBER:
            bot.send_message(chat, f"❌ Insufficient credit.\n💰 Balance: {get_credit(uid)}\nCost: {CREDIT_PER_NUMBER}")
            return

        best_range = pick_best_range(ranges)
        if not best_range:
            bot.send_message(chat, "❌ No range")
            return

        # deduct credit before request
        if not deduct_credit(uid, CREDIT_PER_NUMBER):
            bot.send_message(chat, "❌ Failed to deduct credit")
            return

        fetch_number(chat, best_range, msg_id, uid)

    # ----- ADMIN PANEL -----
    elif c.data == "admin_home":
        admin_panel(chat)

    elif c.data == "add_srv":
        msg = bot.send_message(chat, "Send service name:")
        bot.register_next_step_handler(msg, step_add_service)

    elif c.data == "list_srv":
        d = load_data()
        text = "📁 Services:\n"
        for sid, s in d["services"].items():
            text += f"- {s['name']} ({sid})\n"
        bot.send_message(chat, text or "No services")

    elif c.data == "del_srv_menu":
        d = load_data()
        kb = InlineKeyboardMarkup()
        for sid, s in d["services"].items():
            kb.add(InlineKeyboardButton(f"❌ {s['name']}", callback_data=f"del_srv|{sid}"))
        bot.send_message(chat, "Delete service:", reply_markup=kb)

    elif data[0] == "del_srv":
        sid = data[1]
        d = load_data()
        if sid in d["services"]:
            del d["services"][sid]
            save_data(d)
        bot.send_message(chat, "Deleted")

    elif c.data == "add_cnt":
        d = load_data()
        kb = InlineKeyboardMarkup()
        for sid, s in d["services"].items():
            kb.add(InlineKeyboardButton(s["name"], callback_data=f"adm_sel_srv_cnt|{sid}"))
        bot.send_message(chat, "Select service for country:", reply_markup=kb)

    elif data[0] == "adm_sel_srv_cnt":
        sid = data[1]
        user_states[chat] = {"sid": sid}
        msg = bot.send_message(chat, "Send country name:")
        bot.register_next_step_handler(msg, step_add_country)

    elif c.data == "add_rng":
        d = load_data()
        kb = InlineKeyboardMarkup()
        for sid, s in d["services"].items():
            kb.add(InlineKeyboardButton(s["name"], callback_data=f"adm_sel_srv_rng|{sid}"))
        bot.send_message(chat, "Select service:", reply_markup=kb)

    elif data[0] == "adm_sel_srv_rng":
        sid = data[1]
        d = load_data()
        kb = InlineKeyboardMarkup()
        for cid, ctry in d["services"][sid]["countries"].items():
            kb.add(InlineKeyboardButton(ctry["name"], callback_data=f"adm_sel_cnt_rng|{sid}|{cid}"))
        bot.send_message(chat, "Select country:", reply_markup=kb)

    elif data[0] == "adm_sel_cnt_rng":
        sid, cid = data[1], data[2]
        user_states[chat] = {"sid": sid, "cid": cid}
        msg = bot.send_message(chat, "Send range (e.g. 880171XXX):")
        bot.register_next_step_handler(msg, step_add_range)

    elif c.data == "broadcast":
        msg = bot.send_message(chat, "Send broadcast message:")
        bot.register_next_step_handler(msg, step_broadcast)

    elif c.data == "watermark":
        msg = bot.send_message(chat, "Send new watermark:")
        bot.register_next_step_handler(msg, step_watermark)

    elif c.data == "add_credit":
        msg = bot.send_message(chat, "Send: user_id amount (e.g. 12345 10)")
        bot.register_next_step_handler(msg, step_add_credit)

    elif c.data == "view_users":
        d = load_data()
        total = len(d["users"])
        bot.send_message(chat, f"👤 Users: {total}")

    elif c.data == "toggle_fj":
        d = load_data()
        d["force_join_enabled"] = not d.get("force_join_enabled", False)
        save_data(d)
        bot.send_message(chat, f"Force Join: {d['force_join_enabled']}")

    elif c.data == "add_fjc":
        msg = bot.send_message(chat, "Send channel link (t.me/...):")
        bot.register_next_step_handler(msg, step_add_fjc)

    elif c.data == "del_fjc_menu":
        d = load_data()
        kb = InlineKeyboardMarkup()
        for i, link in enumerate(d.get("force_join_channels", [])):
            kb.add(InlineKeyboardButton(f"❌ {link}", callback_data=f"del_fjc|{i}"))
        bot.send_message(chat, "Remove channel:", reply_markup=kb)

    elif data[0] == "del_fjc":
        idx = int(data[1])
        d = load_data()
        if 0 <= idx < len(d.get("force_join_channels", [])):
            d["force_join_channels"].pop(idx)
            save_data(d)
        bot.send_message(chat, "Removed")

    elif c.data == "auto_detect":
        threading.Thread(target=auto_detect_ranges, args=(chat,)).start()

    elif data[0] == "add_suggest":
        sug_id = data[1]
        payload = pending_suggestions.get(sug_id)
        if not payload:
            bot.send_message(chat, "Expired")
            return
        sid, country_name, rng = payload["sid"], payload["country"], payload["range"]
        d = load_data()
        # find or create country
        cid = None
        for k, v in d["services"][sid]["countries"].items():
            if v["name"].lower() == country_name.lower():
                cid = k
                break
        if not cid:
            cid = "c_" + str(uuid.uuid4())[:6]
            d["services"][sid]["countries"][cid] = {"name": country_name, "ranges": {}}
        rid = "r_" + str(uuid.uuid4())[:6]
        d["services"][sid]["countries"][cid]["ranges"][rid] = rng
        save_data(d)
        bot.send_message(chat, f"✅ Added {country_name} → {rng}")

    elif data[0] == "skip_suggest":
        bot.send_message(chat, "Skipped")

# ---------------- ADMIN PANEL ----------------
def admin_panel(chat):
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("➕ Add Service", callback_data="add_srv"),
        InlineKeyboardButton("📁 List Services", callback_data="list_srv"),
    )
    kb.add(
        InlineKeyboardButton("🗑️ Delete Service", callback_data="del_srv_menu"),
        InlineKeyboardButton("➕ Add Country", callback_data="add_cnt"),
    )
    kb.add(
        InlineKeyboardButton("➕ Add Range", callback_data="add_rng"),
        InlineKeyboardButton("💰 Add Credit", callback_data="add_credit"),
    )
    kb.add(
        InlineKeyboardButton("📢 Broadcast", callback_data="broadcast"),
        InlineKeyboardButton("💎 Watermark", callback_data="watermark"),
    )
    kb.add(
        InlineKeyboardButton("👤 Users", callback_data="view_users"),
        InlineKeyboardButton("🔒 Toggle Force Join", callback_data="toggle_fj"),
    )
    kb.add(
        InlineKeyboardButton("➕ Add Channel", callback_data="add_fjc"),
        InlineKeyboardButton("🗑️ Remove Channel", callback_data="del_fjc_menu"),
    )
    kb.add(
        InlineKeyboardButton("🤖 Auto Detect Range", callback_data="auto_detect"),
    )
    bot.send_message(chat, "⚙️ ADMIN PANEL", reply_markup=kb)

# ---------------- ADMIN STEPS ----------------
def step_add_service(m):
    d = load_data()
    sid = "s_" + str(uuid.uuid4())[:6]
    d["services"][sid] = {"name": m.text.strip(), "countries": {}}
    save_data(d)
    bot.send_message(m.chat.id, "✅ Service added")

def step_add_country(m):
    state = user_states.get(m.chat.id, {})
    sid = state.get("sid")
    if not sid:
        bot.send_message(m.chat.id, "❌ Error")
        return
    d = load_data()
    cid = "c_" + str(uuid.uuid4())[:6]
    d["services"][sid]["countries"][cid] = {"name": m.text.strip(), "ranges": {}}
    save_data(d)
    bot.send_message(m.chat.id, "✅ Country added")

def step_add_range(m):
    state = user_states.get(m.chat.id, {})
    sid, cid = state.get("sid"), state.get("cid")
    if not sid or not cid:
        bot.send_message(m.chat.id, "❌ Error")
        return
    rng = m.text.strip()
    if not re.match(r"^[0-9]{5,}X+$", rng):
        # allow also plain prefix like 88017
        pass
    d = load_data()
    rid = "r_" + str(uuid.uuid4())[:6]
    d["services"][sid]["countries"][cid]["ranges"][rid] = rng
    save_data(d)
    bot.send_message(m.chat.id, "✅ Range added")

def step_broadcast(m):
    d = load_data()
    ok, fail = 0, 0
    for uid in d["users"].keys():
        try:
            bot.send_message(int(uid), m.text)
            ok += 1
            time.sleep(0.03)
        except:
            fail += 1
    bot.send_message(m.chat.id, f"Done\nSent: {ok}\nFailed: {fail}")

def step_watermark(m):
    d = load_data()
    d["watermark"] = m.text
    save_data(d)
    bot.send_message(m.chat.id, "✅ Updated")

def step_add_credit(m):
    try:
        uid, amt = m.text.strip().split()
        add_credit(int(uid), int(amt))
        bot.send_message(m.chat.id, "✅ Credit added")
    except:
        bot.send_message(m.chat.id, "❌ Format: user_id amount")

def step_add_fjc(m):
    link = m.text.strip()
    d = load_data()
    d.setdefault("force_join_channels", []).append(link)
    save_data(d)
    bot.send_message(m.chat.id, "✅ Added")

# ---------------- NUMBER ----------------
def fetch_number(chat, rng, msg_id, uid):
    try:
        bot.edit_message_text("⏳ Getting number...", chat, msg_id)
    except:
        pass

    try:
        res = requests.post(
            f"{BASE_URL}/api/v1/numbers/get",
            json={"range": rng, "format": "normal"},
            headers={"X-API-Key": API_KEY},
            timeout=15
        ).json()

        if res.get("success"):
            number = res.get("number")
            nid = res.get("number_id")
            d = load_data()
            watermark = d.get("watermark", "VIP BOT")

            bot.edit_message_text(
                f"📱 <code>{number}</code>\n⏳ Waiting OTP...\n\n{watermark}",
                chat, msg_id, parse_mode="HTML"
            )

            active_polls[str(chat)] = True
            threading.Thread(target=poll_otp, args=(chat, nid, number, msg_id)).start()
        else:
            bot.edit_message_text("❌ Number not available", chat, msg_id)
            # refund credit on failure
            add_credit(uid, CREDIT_PER_NUMBER)
    except:
        bot.edit_message_text("⚠️ Server Error", chat, msg_id)
        add_credit(uid, CREDIT_PER_NUMBER)

def poll_otp(chat, nid, number, msg_id):
    start = time.time()
    while time.time() - start < 600:
        if not active_polls.get(str(chat), False):
            return
        try:
            r = requests.get(
                f"{BASE_URL}/api/v1/numbers/{nid}/sms",
                headers={"X-API-Key": API_KEY},
                timeout=15
            ).json()
            if r.get("otp"):
                otp = r.get("otp")
                bot.edit_message_text(
                    f"✅ DONE\n\n📱 <code>{number}</code>",
                    chat, msg_id, parse_mode="HTML"
                )
                bot.send_message(
                    chat,
                    f"🔐 OTP RECEIVED\n\n<code>{otp}</code>",
                    parse_mode="HTML"
                )
                active_polls[str(chat)] = False
                return
        except:
            pass
        time.sleep(3)
    bot.send_message(chat, "⏰ Timeout - No OTP received")
    active_polls[str(chat)] = False

# ---------------- AUTO DETECT (SAFE) ----------------
def detect_range_from_number(num):
    s = str(num)
    if len(s) >= 6:
        return s[:6] + "XXX"
    return None

def guess_service_from_text(text):
    t = text.lower()
    if "whatsapp" in t:
        return "whatsapp"
    if "telegram" in t:
        return "telegram"
    if "instagram" in t or "facebook" in t:
        return "facebook"
    return "other"

def auto_detect_ranges(chat):
    bot.send_message(chat, "🔎 Scanning logs for active ranges...")
    try:
        headers = {"X-API-Key": API_KEY, "Cache-Control": "no-cache"}
        res = requests.get(f"{BASE_URL}/api/v1/console/logs?limit=200", headers=headers, timeout=15).json()
    except:
        bot.send_message(chat, "❌ Failed to fetch logs")
        return

    if not res.get("success"):
        bot.send_message(chat, "❌ No data")
        return

    # count ranges by (service, country, range)
    counts = defaultdict(int)
    for item in res.get("data", []):
        num = str(item.get("number", ""))
        sms = str(item.get("sms", ""))
        app = str(item.get("app_name", ""))
        country = str(item.get("country", "Unknown"))
        svc = guess_service_from_text(sms + " " + app)
        rng = detect_range_from_number(num)
        if rng:
            key = (svc, country, rng)
            counts[key] += 1

    # pick top suggestions
    top = sorted(counts.items(), key=lambda x: x[1], reverse=True)[:10]
    if not top:
        bot.send_message(chat, "❌ No active ranges found")
        return

    d = load_data()

    # ensure services exist (create if missing)
    svc_name_to_id = {}
    for sid, s in d["services"].items():
        svc_name_to_id[s["name"].lower()] = sid

    for (svc, country, rng), cnt in top:
        # ensure service id
        sid = svc_name_to_id.get(svc)
        if not sid:
            sid = "s_" + str(uuid.uuid4())[:6]
            d["services"][sid] = {"name": svc, "countries": {}}
            svc_name_to_id[svc] = sid
            save_data(d)

        sug_id = "sg_" + str(uuid.uuid4())[:6]
        pending_suggestions[sug_id] = {"sid": sid, "country": country, "range": rng}

        kb = InlineKeyboardMarkup()
        kb.add(
            InlineKeyboardButton("✅ Add", callback_data=f"add_suggest|{sug_id}"),
            InlineKeyboardButton("❌ Skip", callback_data=f"skip_suggest|{sug_id}")
        )
        bot.send_message(chat, f"🔥 Found: {svc.upper()} | {country} → <code>{rng}</code> ({cnt} OTP)", parse_mode="HTML", reply_markup=kb)

# ---------------- RUN ----------------
print("🚀 FINAL BOT RUNNING...")
bot.infinity_polling()
