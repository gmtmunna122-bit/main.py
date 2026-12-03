import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
import requests
import time
import uuid
import threading
from concurrent.futures import ThreadPoolExecutor

# ==================== কনফিগারেশন ====================
BOT_TOKEN = '8419992398:AAG-3OxeEXBd-QE0kRtOssR3wRGxt12BdjQ'
FIVESIM_API_KEY = 'eyJhbGciOiJSUzUxMiIsInR5cCI6IkpXVCJ9.eyJleHAiOjE4MTMyMDc0NTQsImlhdCI6MTc4MTY3MTQ1NCwicmF5IjoiZjJiZmFkODUzMjg0YjMwODdlYTU3Yjg2MjkxMmZmMzQiLCJzdWIiOjQwMjcxMTl9.pW51XrxR71UZjs1x3PHGdYe2jMtiNrtLlvQZt3s-8qP8YX3UBJCXdswh1ynhVpnNmjsVWwhx-s14IzA2OXk06tYC4T97mX5XPvRrSaij0tkQgMs0YofFeW5hMCG5Cv2eRJpU87TiLhlKYxGYWsDrjUN6cX_6sKQqMNUb6Uo9nN1o8n2b1aYzzCg5pH5oCookAluCGii3cH68OFX5bKvB_bfxPRVwR5xQ_mss5BNaAa4ohHRit47l6ueNxSytBPW-r011lXAhorOBZx5VE6UM-M7gtiNN79_IX9YZTT1aHVaS_Y8UEcnAN1TM0ugOofSmKk2dSnWCnqNZQShhCwP4fw'
ADMIN_ID = 1472145549
# ====================================================

bot = telebot.TeleBot(BOT_TOKEN)

COUNTRY = 'hongkong'
PRODUCT = 'microsoft'
HEADERS = {
    'Authorization': f'Bearer {FIVESIM_API_KEY}',
    'Accept': 'application/json'
}

ALLOWED_SERIALS = {'85270', '85247', '85259', '85256', '85244'}

active_scans = {}
user_orders = {}
bulk_cancel_store = {}
button_mapping = {}
auto_listeners = {}
otp_cache = {}
allowed_users = set()
pending_requests = {}
pending_prefix_add = {}
numbers_lock = threading.Lock()

# ══════════════════════════════════════════
# ACCESS CONTROL
# ══════════════════════════════════════════
def is_allowed(user_id):
    return user_id == ADMIN_ID or user_id in allowed_users

def require_access(message):
    user = message.from_user
    if is_allowed(user.id):
        return True
    if user.id not in pending_requests:
        pending_requests[user.id] = {
            'name': f"{user.first_name or ''} {user.last_name or ''}".strip(),
            'username': f"@{user.username}" if user.username else "No username"
        }
        markup = InlineKeyboardMarkup()
        markup.add(
            InlineKeyboardButton("✅ Approve", callback_data=f"approve_{user.id}"),
            InlineKeyboardButton("❌ Deny", callback_data=f"deny_{user.id}")
        )
        try:
            bot.send_message(
                ADMIN_ID,
                f"🔔 *New Access Request!*\n\n"
                f"👤 *Name:* {pending_requests[user.id]['name']}\n"
                f"🆔 *Username:* {pending_requests[user.id]['username']}\n"
                f"🔢 *User ID:* `{user.id}`",
                parse_mode="Markdown", reply_markup=markup
            )
        except:
            pass
    bot.send_message(
        message.chat.id,
        "⛔ *Access Denied!*\n\nআপনার অ্যাক্সেস নেই।\nAdmin এর কাছে request পাঠানো হয়েছে।",
        parse_mode="Markdown"
    )
    return False

# ══════════════════════════════════════════
# KEYBOARDS
# ══════════════════════════════════════════
def get_main_keyboard(user_id=None):
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("📲  নম্বর সংগ্রহ করো", callback_data="get_6_numbers"))
    markup.add(InlineKeyboardButton("💳  ব্যালেন্স চেক", callback_data="check_bot_balance"))
    if user_id == ADMIN_ID:
        markup.row(
            InlineKeyboardButton("👥 ইউজার ম্যানেজ", callback_data="manage_users"),
            InlineKeyboardButton("⚙️ প্রিফিক্স", callback_data="manage_prefix")
        )
    return markup

def get_5sim_balance():
    try:
        res = requests.get("https://5sim.net/v1/user/profile", headers=HEADERS, timeout=6)
        if res.status_code == 200:
            bal = res.json().get('balance', 0)
            return f"{bal:.2f} EUR"
    except:
        pass
    return "N/A"

# ══════════════════════════════════════════
# START
# ══════════════════════════════════════════
@bot.message_handler(commands=['start'])
def send_welcome(message):
    if not require_access(message):
        return
    user_id = message.from_user.id
    prefix_display = "  •  ".join(sorted(ALLOWED_SERIALS)) if ALLOWED_SERIALS else "কোনো prefix নেই"
    welcome_text = (
        "╔═══════════════════════╗\n"
        "      🤖  *GMT EXTRA BOT*\n"
        "╚═══════════════════════╝\n\n"
        "স্বাগতম! এই বট স্বয়ংক্রিয়ভাবে\n"
        "HK নম্বর সংগ্রহ করে OTP এনে দেয়।\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🎯 *Active Prefix:*\n`{prefix_display}`\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "নিচের বাটন থেকে শুরু করুন 👇"
    )
    bot.send_message(message.chat.id, welcome_text, parse_mode="Markdown", reply_markup=get_main_keyboard(user_id))

# ══════════════════════════════════════════
# APPROVE / DENY
# ══════════════════════════════════════════
@bot.callback_query_handler(func=lambda call: call.data.startswith("approve_"))
def approve_user(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "❌ Only admin!"); return
    target_id = int(call.data.replace("approve_", ""))
    allowed_users.add(target_id)
    info = pending_requests.pop(target_id, {})
    bot.answer_callback_query(call.id, "✅ Approved!")
    try:
        bot.edit_message_text(
            f"✅ *Approved:* {info.get('name','User')} (`{target_id}`)",
            chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="Markdown"
        )
    except: pass
    try:
        bot.send_message(target_id, "✅ *আপনার অ্যাক্সেস অনুমোদন হয়েছে!*\nএখন /start দিন।", parse_mode="Markdown")
    except: pass

@bot.callback_query_handler(func=lambda call: call.data.startswith("deny_"))
def deny_user(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "❌ Only admin!"); return
    target_id = int(call.data.replace("deny_", ""))
    info = pending_requests.pop(target_id, {})
    allowed_users.discard(target_id)
    bot.answer_callback_query(call.id, "🚫 Denied!")
    try:
        bot.edit_message_text(
            f"🚫 *Denied:* {info.get('name','User')} (`{target_id}`)",
            chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="Markdown"
        )
    except: pass
    try:
        bot.send_message(target_id, "❌ *আপনার অ্যাক্সেস অনুমোদন হয়নি।*", parse_mode="Markdown")
    except: pass

# ══════════════════════════════════════════
# MANAGE USERS
# ══════════════════════════════════════════
def send_user_panel(chat_id, message_id=None):
    text = (
        "╔═══════════════════════╗\n"
        "     👥  *User Management*\n"
        "╚═══════════════════════╝\n\n"
    )
    if allowed_users:
        text += "✅ *Approved Users:*\n"
        for uid in allowed_users:
            text += f"  • `{uid}`\n"
    else:
        text += "✅ *Approved Users:* None\n"

    if pending_requests:
        text += "\n⏳ *Pending Requests:*\n"
        for uid, info in pending_requests.items():
            text += f"  • {info['name']} ({info['username']}) — `{uid}`\n"
    else:
        text += "\n⏳ *Pending Requests:* None\n"

    markup = InlineKeyboardMarkup()
    for uid, info in pending_requests.items():
        markup.row(
            InlineKeyboardButton(f"✅ {info['name']}", callback_data=f"approve_{uid}"),
            InlineKeyboardButton("❌ Deny", callback_data=f"deny_{uid}")
        )
    for uid in list(allowed_users):
        markup.add(InlineKeyboardButton(f"🚫 Revoke {uid}", callback_data=f"revoke_{uid}"))
    markup.add(InlineKeyboardButton("🔙 Back", callback_data="back_main"))

    try:
        if message_id:
            bot.edit_message_text(text, chat_id=chat_id, message_id=message_id, parse_mode="Markdown", reply_markup=markup)
        else:
            bot.send_message(chat_id, text, parse_mode="Markdown", reply_markup=markup)
    except:
        bot.send_message(chat_id, text, parse_mode="Markdown", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == "manage_users")
def manage_users_handler(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "❌ Only admin!"); return
    bot.answer_callback_query(call.id)
    send_user_panel(call.message.chat.id, call.message.message_id)

@bot.callback_query_handler(func=lambda call: call.data.startswith("revoke_"))
def revoke_user(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "❌ Only admin!"); return
    target_id = int(call.data.replace("revoke_", ""))
    allowed_users.discard(target_id)
    bot.answer_callback_query(call.id, f"🚫 Revoked!")
    try:
        bot.send_message(target_id, "🚫 *আপনার অ্যাক্সেস বাতিল করা হয়েছে।*", parse_mode="Markdown")
    except: pass
    send_user_panel(call.message.chat.id, call.message.message_id)

@bot.message_handler(commands=['adduser'])
def add_user_cmd(message):
    if message.from_user.id != ADMIN_ID: return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        bot.send_message(message.chat.id, "⚠️ Usage: `/adduser 123456789`", parse_mode="Markdown"); return
    target_id = int(parts[1])
    allowed_users.add(target_id)
    pending_requests.pop(target_id, None)
    bot.send_message(message.chat.id, f"✅ User `{target_id}` added!", parse_mode="Markdown")
    try:
        bot.send_message(target_id, "✅ *আপনার অ্যাক্সেস অনুমোদন হয়েছে!* এখন /start দিন।", parse_mode="Markdown")
    except: pass

@bot.message_handler(commands=['removeuser'])
def remove_user_cmd(message):
    if message.from_user.id != ADMIN_ID: return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        bot.send_message(message.chat.id, "⚠️ Usage: `/removeuser 123456789`", parse_mode="Markdown"); return
    target_id = int(parts[1])
    if target_id in allowed_users:
        allowed_users.discard(target_id)
        bot.send_message(message.chat.id, f"🚫 User `{target_id}` removed!", parse_mode="Markdown")
        try:
            bot.send_message(target_id, "🚫 *আপনার অ্যাক্সেস বাতিল করা হয়েছে।*", parse_mode="Markdown")
        except: pass
    else:
        bot.send_message(message.chat.id, f"⚠️ User `{target_id}` list এ নেই।", parse_mode="Markdown")

@bot.message_handler(commands=['users'])
def list_users_cmd(message):
    if message.from_user.id != ADMIN_ID: return
    text = "👥 *Allowed Users:*\n"
    for uid in allowed_users:
        text += f"  • `{uid}`\n"
    if not allowed_users:
        text += "  None\n"
    bot.send_message(message.chat.id, text, parse_mode="Markdown")

# ══════════════════════════════════════════
# MANAGE PREFIX
# ══════════════════════════════════════════
def get_prefix_panel_text():
    if ALLOWED_SERIALS:
        lines = "\n".join(f"  • `{p}`" for p in sorted(ALLOWED_SERIALS))
        prefix_block = f"✅ *Active Prefixes ({len(ALLOWED_SERIALS)} টি):*\n{lines}"
    else:
        prefix_block = "⚠️ কোনো prefix নেই"
    return (
        "╔═══════════════════════╗\n"
        "      ⚙️  *Prefix Manager*\n"
        "╚═══════════════════════╝\n\n"
        f"{prefix_block}\n\n"
        "_prefix বাটনে ক্লিক করলে সরে যাবে_"
    )

def get_prefix_panel_markup():
    markup = InlineKeyboardMarkup()
    for prefix in sorted(ALLOWED_SERIALS):
        markup.add(InlineKeyboardButton(f"🟢 {prefix}   ✖ Remove", callback_data=f"rmpfx_{prefix}"))
    markup.add(InlineKeyboardButton("➕  নতুন Prefix Add করো", callback_data="add_prefix_start"))
    markup.add(InlineKeyboardButton("🔙 Back", callback_data="back_main"))
    return markup

@bot.callback_query_handler(func=lambda call: call.data == "manage_prefix")
def manage_prefix_handler(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "❌ Only admin!"); return
    bot.answer_callback_query(call.id)
    try:
        bot.edit_message_text(
            get_prefix_panel_text(), chat_id=call.message.chat.id,
            message_id=call.message.message_id, parse_mode="Markdown",
            reply_markup=get_prefix_panel_markup()
        )
    except:
        bot.send_message(call.message.chat.id, get_prefix_panel_text(), parse_mode="Markdown", reply_markup=get_prefix_panel_markup())

@bot.callback_query_handler(func=lambda call: call.data.startswith("rmpfx_"))
def remove_prefix_btn(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "❌ Only admin!"); return
    prefix = call.data.replace("rmpfx_", "")
    ALLOWED_SERIALS.discard(prefix)
    bot.answer_callback_query(call.id, f"✅ {prefix} removed!")
    try:
        bot.edit_message_text(
            get_prefix_panel_text(), chat_id=call.message.chat.id,
            message_id=call.message.message_id, parse_mode="Markdown",
            reply_markup=get_prefix_panel_markup()
        )
    except: pass

@bot.callback_query_handler(func=lambda call: call.data == "add_prefix_start")
def add_prefix_start(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "❌ Only admin!"); return
    bot.answer_callback_query(call.id)
    pending_prefix_add[call.from_user.id] = True
    cancel_markup = InlineKeyboardMarkup()
    cancel_markup.add(InlineKeyboardButton("❌ Cancel", callback_data="cancel_prefix_add"))
    bot.send_message(
        call.message.chat.id,
        "✏️ *নতুন prefix টাইপ করুন:*\n\nউদাহরণ: `85270`\n_কমপক্ষে ৫ সংখ্যা হতে হবে_",
        parse_mode="Markdown", reply_markup=cancel_markup
    )

@bot.callback_query_handler(func=lambda call: call.data == "cancel_prefix_add")
def cancel_prefix_add(call):
    pending_prefix_add.pop(call.from_user.id, None)
    bot.answer_callback_query(call.id, "Cancelled")
    try:
        bot.edit_message_text(
            get_prefix_panel_text(), chat_id=call.message.chat.id,
            message_id=call.message.message_id, parse_mode="Markdown",
            reply_markup=get_prefix_panel_markup()
        )
    except:
        bot.send_message(call.message.chat.id, get_prefix_panel_text(), parse_mode="Markdown", reply_markup=get_prefix_panel_markup())

@bot.message_handler(func=lambda msg: msg.from_user.id in pending_prefix_add)
def receive_new_prefix(message):
    if message.from_user.id != ADMIN_ID: return
    prefix = message.text.strip()
    pending_prefix_add.pop(message.from_user.id, None)
    if not prefix.isdigit() or len(prefix) < 5:
        bot.send_message(message.chat.id, "⚠️ কমপক্ষে ৫ সংখ্যার prefix দিন! যেমন: `85270`", parse_mode="Markdown")
        pending_prefix_add[message.from_user.id] = True
        return
    ALLOWED_SERIALS.add(prefix)
    bot.send_message(
        message.chat.id,
        f"✅ Prefix `{prefix}` সফলভাবে যোগ হয়েছে!",
        parse_mode="Markdown", reply_markup=get_prefix_panel_markup()
    )

@bot.message_handler(commands=['addprefix'])
def add_prefix_cmd(message):
    if message.from_user.id != ADMIN_ID: return
    parts = message.text.split()
    if len(parts) < 2:
        bot.send_message(message.chat.id, "⚠️ Usage: `/addprefix 85270`", parse_mode="Markdown"); return
    prefix = parts[1].strip()
    if not prefix.isdigit() or len(prefix) < 5:
        bot.send_message(message.chat.id, "⚠️ কমপক্ষে ৫ সংখ্যার prefix দিন!", parse_mode="Markdown"); return
    ALLOWED_SERIALS.add(prefix)
    bot.send_message(message.chat.id, f"✅ `{prefix}` added!\n*Active:* `{', '.join(sorted(ALLOWED_SERIALS))}`", parse_mode="Markdown")

@bot.message_handler(commands=['removeprefix'])
def remove_prefix_cmd(message):
    if message.from_user.id != ADMIN_ID: return
    parts = message.text.split()
    if len(parts) < 2:
        bot.send_message(message.chat.id, "⚠️ Usage: `/removeprefix 85270`", parse_mode="Markdown"); return
    prefix = parts[1].strip()
    if prefix in ALLOWED_SERIALS:
        ALLOWED_SERIALS.discard(prefix)
        bot.send_message(message.chat.id, f"🚫 `{prefix}` removed!", parse_mode="Markdown")
    else:
        bot.send_message(message.chat.id, f"⚠️ `{prefix}` list এ নেই।", parse_mode="Markdown")

# ══════════════════════════════════════════
# BACK / BALANCE
# ══════════════════════════════════════════
@bot.callback_query_handler(func=lambda call: call.data == "back_main")
def back_main(call):
    bot.answer_callback_query(call.id)
    prefix_display = "  •  ".join(sorted(ALLOWED_SERIALS)) if ALLOWED_SERIALS else "কোনো prefix নেই"
    welcome_text = (
        "╔═══════════════════════╗\n"
        "      🤖  *GMT EXTRA BOT*\n"
        "╚═══════════════════════╝\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🎯 *Active Prefix:*\n`{prefix_display}`\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "নিচের বাটন থেকে শুরু করুন 👇"
    )
    try:
        bot.edit_message_text(welcome_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="Markdown", reply_markup=get_main_keyboard(call.from_user.id))
    except:
        bot.send_message(call.message.chat.id, welcome_text, parse_mode="Markdown", reply_markup=get_main_keyboard(call.from_user.id))

@bot.callback_query_handler(func=lambda call: call.data == "check_bot_balance")
def check_balance_handler(call):
    if not is_allowed(call.from_user.id):
        bot.answer_callback_query(call.id, "⛔ Access Denied!"); return
    bot.answer_callback_query(call.id, "Checking...")
    current_balance = get_5sim_balance()
    balance_text = (
        "╔═══════════════════════╗\n"
        "      💳  *5SIM ব্যালেন্স*\n"
        "╚═══════════════════════╝\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💰  *মোট ব্যালেন্স:*  `{current_balance}`\n"
        "━━━━━━━━━━━━━━━━━━━━━━"
    )
    bot.send_message(call.message.chat.id, balance_text, parse_mode="Markdown", reply_markup=get_main_keyboard(call.from_user.id))

# ══════════════════════════════════════════
# SCANNING CORE
# ══════════════════════════════════════════
def single_dispatch_worker(chat_id, successful_numbers):
    if chat_id not in active_scans or active_scans[chat_id]['status'] == 'stopped':
        return
    with numbers_lock:
        if len(successful_numbers) >= 6:
            return
    try:
        buy_url = f"https://5sim.net/v1/user/buy/activation/{COUNTRY}/any/{PRODUCT}"
        response = requests.get(buy_url, headers=HEADERS, timeout=10)
        if chat_id in active_scans:
            active_scans[chat_id]['dispatches_sent'] += 1
        if response.status_code == 200:
            data = response.json()
            order_id = data.get('id')
            phone_raw = data.get('phone', '')
            # + এবং space বাদ দিই
            phone_number = phone_raw.replace('+', '').replace(' ', '')
            # match check — serial গুলো দিয়ে startswith
            is_matched = any(phone_number.startswith(serial) for serial in ALLOWED_SERIALS)
            with numbers_lock:
                already_full = len(successful_numbers) >= 6
            if is_matched and not already_full:
                with numbers_lock:
                    if len(successful_numbers) < 6:
                        successful_numbers.append({'id': order_id, 'phone': phone_number})
                        if chat_id in active_scans:
                            active_scans[chat_id]['pending_orders'].append(order_id)
                        return
            # match না হলে cancel
            try:
                requests.get(f"https://5sim.net/v1/user/cancel/{order_id}", headers=HEADERS, timeout=5)
            except: pass
            if chat_id in active_scans:
                active_scans[chat_id]['wrong_canceled'] += 1
        elif response.status_code == 400:
            time.sleep(0.2)
    except:
        pass

def auto_otp_listener(chat_id, order_id, phone, idx):
    start_time = time.time()
    sent_otps = set()
    main_number = phone[3:] if phone.startswith('852') else phone
    session = requests.Session()
    session.headers.update(HEADERS)

    while time.time() - start_time < 1200:
        if auto_listeners.get(order_id) in ('cancelled', 'done'):
            break
        try:
            response = session.get(f"https://5sim.net/v1/user/check/{order_id}", timeout=5)
            if response.status_code == 200:
                for sms in response.json().get('sms', []):
                    otp_code = sms.get('code', 'N/A')
                    if otp_code not in sent_otps:
                        sent_otps.add(otp_code)
                        otp_cache[order_id] = otp_code
                        auto_listeners[order_id] = 'done'
                        bot.send_message(
                            chat_id,
                            "╔═══════════════════════╗\n"
                            f"   🎉  *OTP পাওয়া গেছে! [{idx}]*\n"
                            "╚═══════════════════════╝\n\n"
                            f"📱  *নম্বর:*  `+852{main_number}`\n"
                            "━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"🔑  *OTP কোড:*  `{otp_code}`\n"
                            "━━━━━━━━━━━━━━━━━━━━━━",
                            parse_mode="Markdown"
                        )
                        return
            elif response.status_code in (404, 400):
                break
        except:
            pass
        time.sleep(0.5)

def run_scan(chat_id, user_id, status_msg_id):
    cancel_markup = InlineKeyboardMarkup()
    cancel_markup.add(InlineKeyboardButton("🛑  স্ক্যান বন্ধ করো", callback_data="cancel_all_scans"))

    successful_numbers = []
    last_update_time = time.time()

    while True:
        with numbers_lock:
            count = len(successful_numbers)
        if count >= 6 or active_scans.get(chat_id, {}).get('status') != 'running':
            break
        if active_scans.get(chat_id, {}).get('dispatches_sent', 0) > 600:
            break

        with numbers_lock:
            needed = 6 - len(successful_numbers)
        batch_size = max(needed * 3, 10)

        with ThreadPoolExecutor(max_workers=batch_size) as executor:
            futures = [executor.submit(single_dispatch_worker, chat_id, successful_numbers) for _ in range(batch_size)]
            for f in futures:
                try:
                    f.result(timeout=15)
                except: pass

        with numbers_lock:
            count = len(successful_numbers)
        if count >= 6:
            break

        if time.time() - last_update_time > 1.5:
            current_balance = get_5sim_balance()
            hits = active_scans.get(chat_id, {}).get('dispatches_sent', 0)
            wrong = active_scans.get(chat_id, {}).get('wrong_canceled', 0)
            try:
                updated_text = (
                    "╔═══════════════════════╗\n"
                    "     🔍  *স্ক্যান চলছে...*\n"
                    "╚═══════════════════════╝\n\n"
                    f"💳  ব্যালেন্স:       `{current_balance}`\n"
                    "━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"🚀  মোট হিট:        `{hits}`\n"
                    f"🗑️  বাতিল (ভুল):   `{wrong}`\n"
                    f"✅  ম্যাচ পাওয়া:   `{count} / 6`\n"
                    "━━━━━━━━━━━━━━━━━━━━━━"
                )
                bot.edit_message_text(updated_text, chat_id=chat_id, message_id=status_msg_id, parse_mode="Markdown", reply_markup=cancel_markup)
                last_update_time = time.time()
            except: pass

    with numbers_lock:
        final_numbers = list(successful_numbers)

    order_id_list = list(active_scans.get(chat_id, {}).get('pending_orders', []))
    active_scans.pop(chat_id, None)

    try:
        bot.delete_message(chat_id, status_msg_id)
    except: pass

    if not final_numbers:
        bot.send_message(chat_id, "❌ কোনো matched number পাওয়া যায়নি।", reply_markup=get_main_keyboard(user_id))
        return

    markup = InlineKeyboardMarkup()
    response_text = (
        "╔═══════════════════════╗\n"
        f"   ✅  *{len(final_numbers)} টি নম্বর পাওয়া গেছে!*\n"
        "╚═══════════════════════╝\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
    )

    for idx, item in enumerate(final_numbers, start=1):
        o_id = item['id']
        o_phone = item['phone']
        user_orders[o_id] = o_phone
        main_number = o_phone[3:] if o_phone.startswith('852') else o_phone
        response_text += f"{idx}. 📞 +852`{main_number}`\n"
        auto_listeners[o_id] = 'listening'
        threading.Thread(target=auto_otp_listener, args=(chat_id, o_id, o_phone, idx), daemon=True).start()

    response_text += "━━━━━━━━━━━━━━━━━━━━━━\n💬 OTP আসলে auto alert পাবেন।"
    unique_token = str(uuid.uuid4())[:8]
    bulk_cancel_store[unique_token] = order_id_list
    markup.add(InlineKeyboardButton("🗑️  সব নম্বর বাতিল করো", callback_data=f"bc_{unique_token}"))
    markup.add(InlineKeyboardButton("🔄  আরও নম্বর সংগ্রহ করো", callback_data="get_6_numbers"))
    bot.send_message(chat_id, response_text, parse_mode="Markdown", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == "get_6_numbers")
def fetch_six_numbers(call):
    if not is_allowed(call.from_user.id):
        bot.answer_callback_query(call.id, "⛔ Access Denied!"); return
    chat_id = call.message.chat.id
    bot.answer_callback_query(call.id, "Scanning Started...")

    if chat_id in active_scans:
        active_scans[chat_id]['status'] = 'stopped'

    active_scans[chat_id] = {
        'status': 'running',
        'pending_orders': [],
        'dispatches_sent': 0,
        'wrong_canceled': 0
    }

    current_balance = get_5sim_balance()
    status_text = (
        "╔═══════════════════════╗\n"
        "     🔍  *স্ক্যান চলছে...*\n"
        "╚═══════════════════════╝\n\n"
        f"💳  ব্যালেন্স:       `{current_balance}`\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "🚀  মোট হিট:        `0`\n"
        "🗑️  বাতিল (ভুল):   `0`\n"
        "✅  ম্যাচ পাওয়া:   `0 / 6`\n"
        "━━━━━━━━━━━━━━━━━━━━━━"
    )
    cancel_markup = InlineKeyboardMarkup()
    cancel_markup.add(InlineKeyboardButton("🛑  স্ক্যান বন্ধ করো", callback_data="cancel_all_scans"))
    status_msg = bot.send_message(chat_id, status_text, parse_mode="Markdown", reply_markup=cancel_markup)

    threading.Thread(
        target=run_scan,
        args=(chat_id, call.from_user.id, status_msg.message_id),
        daemon=True
    ).start()

# ══════════════════════════════════════════
# CANCEL
# ══════════════════════════════════════════
@bot.callback_query_handler(func=lambda call: call.data.startswith("bc_"))
def bulk_cancel_handler(call):
    if not is_allowed(call.from_user.id):
        bot.answer_callback_query(call.id, "⛔ Access Denied!"); return
    chat_id = call.message.chat.id
    bot.answer_callback_query(call.id, "Canceling...")
    token = call.data.replace("bc_", "")
    for o_id in bulk_cancel_store.get(token, []):
        auto_listeners[o_id] = 'cancelled'
        otp_cache.pop(o_id, None)
        try:
            requests.get(f"https://5sim.net/v1/user/cancel/{o_id}", headers=HEADERS, timeout=5)
        except: pass
    bulk_cancel_store.pop(token, None)
    try:
        bot.delete_message(chat_id, call.message.message_id)
    except: pass
    bot.send_message(chat_id, "🛑 *সব নম্বর বাতিল করা হয়েছে!*", parse_mode="Markdown", reply_markup=get_main_keyboard(call.from_user.id))

@bot.callback_query_handler(func=lambda call: call.data == "cancel_all_scans")
def cancel_all_scans_handler(call):
    if not is_allowed(call.from_user.id):
        bot.answer_callback_query(call.id, "⛔ Access Denied!"); return
    chat_id = call.message.chat.id
    bot.answer_callback_query(call.id, "Stopping...")
    if chat_id in active_scans:
        active_scans[chat_id]['status'] = 'stopped'
        for order_id in list(active_scans[chat_id].get('pending_orders', [])):
            auto_listeners[order_id] = 'cancelled'
            otp_cache.pop(order_id, None)
            try:
                requests.get(f"https://5sim.net/v1/user/cancel/{order_id}", headers=HEADERS, timeout=5)
            except: pass
        active_scans.pop(chat_id, None)
    try:
        bot.delete_message(chat_id, call.message.message_id)
    except: pass
    bot.send_message(chat_id, "🛑 *স্ক্যান বন্ধ করা হয়েছে।*", parse_mode="Markdown", reply_markup=get_main_keyboard(call.from_user.id))

# ══════════════════════════════════════════
# CHECK OTP
# ══════════════════════════════════════════
@bot.callback_query_handler(func=lambda call: call.data.startswith("chk_"))
def check_sms(call):
    if not is_allowed(call.from_user.id):
        bot.answer_callback_query(call.id, "⛔ Access Denied!"); return
    chat_id = call.message.chat.id
    order_id = button_mapping.get(call.data)
    if not order_id:
        bot.answer_callback_query(call.id, "❌ Session expired!"); return
    phone = user_orders.get(order_id, "Unknown")
    bot.answer_callback_query(call.id, "Checking OTP...")
    main_number = phone[3:] if phone.startswith('852') else phone

    cached_otp = otp_cache.get(order_id)
    if cached_otp:
        bot.send_message(
            chat_id,
            "╔═══════════════════════╗\n"
            "      🔑  *OTP রেজাল্ট*\n"
            "╚═══════════════════════╝\n\n"
            f"📱  *নম্বর:*  `+852{main_number}`\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🔑  *OTP কোড:*  `{cached_otp}`\n"
            "━━━━━━━━━━━━━━━━━━━━━━",
            parse_mode="Markdown"
        )
        return

    try:
        response = requests.get(f"https://5sim.net/v1/user/check/{order_id}", headers=HEADERS, timeout=8)
        if response.status_code == 200:
            sms_list = response.json().get('sms', [])
            if sms_list:
                latest_otp = sms_list[-1].get('code', 'N/A')
                otp_cache[order_id] = latest_otp
                auto_listeners[order_id] = 'done'
                bot.send_message(
                    chat_id,
                    "╔═══════════════════════╗\n"
                    "      🔑  *OTP রেজাল্ট*\n"
                    "╚═══════════════════════╝\n\n"
                    f"📱  *নম্বর:*  `+852{main_number}`\n"
                    "━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"🔑  *OTP কোড:*  `{latest_otp}`\n"
                    "━━━━━━━━━━━━━━━━━━━━━━",
                    parse_mode="Markdown"
                )
            else:
                bot.send_message(chat_id, f"⏳ এখনো OTP আসেনি `+852{main_number}`\n_একটু পর আবার চেষ্টা করুন_", parse_mode="Markdown")
        else:
            bot.send_message(chat_id, "❌ Order শেষ বা cancel হয়ে গেছে।")
    except Exception as e:
        bot.send_message(chat_id, f"⚠️ Error: {str(e)}")

print("🚀 GMT EXTRA BOT Online...")
bot.infinity_polling()
