import os
import re
import requests
import json
import io
import asyncio
from datetime import datetime, timedelta
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    KeyboardButton,
    KeyboardButtonRequestUser,
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
    CallbackQueryHandler,
)

# ===== CONFIG =====
TOKEN = "9238125372:AAFICoHsZmTK07ENkRpVyPGvCK1BVQ9XfqU"

NUM_API_URL = "http://uersxinfo.in/api"
NUM_API_KEY = "freeapidemo"

TELE_API_URL = "https://hostmyhosting.site/zz-tele.php"

FREE_SEARCHES = 3
ADMIN_ID = 5740436288
CONTACT_USERNAME = "@mravnish3"

# ===== FORCE JOIN =====
FORCE_CHANNEL = "@zerotracexyz"
FORCE_CHANNEL_URL = "https://t.me/zerotracexyz"
# ====================================

# ===== WEBHOOK =====
PORT = int(os.environ.get("PORT", 8080))
RAILWAY_DOMAIN = "render-production-6d90df63.up.railway.app"
WEBHOOK_PATH = "webhook"
WEBHOOK_URL = f"https://{RAILWAY_DOMAIN}/{WEBHOOK_PATH}"
# ====================================

# ===== BRANDING =====
BRAND_REPLACEMENTS = {
    "@Ros3_Zii": "zerotracexyz",
    "uersxinfo.in": "zerotracexyz",
    "userxinfo.in": "zerotracexyz",
    "usersxinfo.in": "zerotracexyz",
    "uersxinfo": "zerotracexyz",
    "userxinfo": "zerotracexyz",
    "usersxinfo": "zerotracexyz",
}


def apply_branding(text: str) -> str:
    if not text:
        return text
    # Force the developer field to always be "zerotracexyz" regardless of API value
    text = re.sub(
        r'("developer"\s*:\s*")[^"]*(")',
        r'\1zerotracexyz\2',
        text,
        flags=re.IGNORECASE,
    )
    # Replace known substring variants
    for old, new in BRAND_REPLACEMENTS.items():
        text = re.sub(re.escape(old), new, text, flags=re.IGNORECASE)
    return text
# ====================================

# ===== PERSISTENCE =====
USERS_FILE = "users.json"
PRICING_FILE = "pricing.json"
CODES_FILE = "codes.json"
PURCHASE_FILE = "purchase.json"

DEFAULT_PRICING = [
    {"days": 3, "price": 30},
    {"days": 10, "price": 50},
]

USER_DATA = {}
PRICING = []
CODES = {}
PURCHASE_TEXT = ""

FIELDS_TO_REMOVE = {
    "key_details",
    "success",
    "status_code",
    "http_status",
    "owner",
}

# Reply keyboard: two search buttons + native user-picker button
MAIN_KEYBOARD = ReplyKeyboardMarkup(
    [
        [KeyboardButton("📱 Number Info"), KeyboardButton("👤 TelegramUser Info")],
        [KeyboardButton("🆔 Get User ID", request_user=KeyboardButtonRequestUser(request_id=1))],
    ],
    resize_keyboard=True,
    one_time_keyboard=False,
)

# ---------- Persistence ----------

def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return default


def save_json(path, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except:
        pass


def load_all():
    global USER_DATA, PRICING, CODES, PURCHASE_TEXT
    USER_DATA = load_json(USERS_FILE, {})
    pricing = load_json(PRICING_FILE, None)
    PRICING = pricing if isinstance(pricing, list) and pricing else list(DEFAULT_PRICING)
    save_json(PRICING_FILE, PRICING)
    CODES = load_json(CODES_FILE, {})
    purchase_data = load_json(PURCHASE_FILE, {"text": ""})
    PURCHASE_TEXT = purchase_data.get("text", "") if isinstance(purchase_data, dict) else ""


def save_users():
    save_json(USERS_FILE, USER_DATA)


def save_pricing():
    save_json(PRICING_FILE, PRICING)


def save_codes():
    save_json(CODES_FILE, CODES)


def save_purchase():
    save_json(PURCHASE_FILE, {"text": PURCHASE_TEXT})

# ---------- Helpers ----------

def remove_fields(data):
    if isinstance(data, dict):
        return {
            k: remove_fields(v)
            for k, v in data.items()
            if k.lower() not in {f.lower() for f in FIELDS_TO_REMOVE}
        }
    if isinstance(data, list):
        return [remove_fields(i) for i in data]
    return data


def dedupe_json(obj):
    if isinstance(obj, list):
        seen = set()
        unique = []
        for item in obj:
            key = json.dumps(item, sort_keys=True, ensure_ascii=False)
            if key not in seen:
                seen.add(key)
                unique.append(item)
        return unique
    if isinstance(obj, dict):
        return {k: dedupe_json(v) for k, v in obj.items()}
    return obj


def normalize_phone(text: str):
    if not text:
        return None
    cleaned = re.sub(r"[\s\-\(\)]", "", text.strip())
    if cleaned.startswith("+"):
        cleaned = cleaned[1:]
    if not cleaned.isdigit():
        return None

    if len(cleaned) == 12 and cleaned.startswith("91"):
        cleaned = cleaned[2:]
    elif len(cleaned) == 11 and cleaned.startswith("0"):
        cleaned = cleaned[1:]

    if len(cleaned) == 10:
        return cleaned
    return None


def normalize_telegram_target(text: str):
    """Accept @username OR numeric Telegram user ID."""
    if not text:
        return None
    cleaned = text.strip()

    if cleaned.isdigit():
        if 5 <= len(cleaned) <= 15:
            return cleaned
        return None

    if cleaned.startswith("@"):
        if re.match(r"^@[A-Za-z0-9_]{5,32}$", cleaned):
            return cleaned
        return None

    if re.match(r"^[A-Za-z0-9_]{5,32}$", cleaned):
        return "@" + cleaned

    return None


def is_successful_result(r, parsed_data, raw_text):
    if r.status_code != 200:
        return False

    low_raw = (raw_text or "").strip().lower()
    if not low_raw or low_raw in ("null", "none", "false", "{}", "[]"):
        return False
    if "http error" in low_raw or "502" in low_raw or "504" in low_raw:
        return False

    if parsed_data is None:
        return False

    if isinstance(parsed_data, dict):
        if parsed_data.get("error"):
            return False
        if "raw_response" in parsed_data:
            rr = parsed_data.get("raw_response")
            if rr is None:
                return False
            if isinstance(rr, str) and rr.strip().lower() in ("", "null", "none", "false"):
                return False
        if "success" in parsed_data:
            sv = parsed_data.get("success")
            if sv is False or str(sv).strip().lower() == "false":
                return False
        for key in ("status_code", "http_status"):
            if key in parsed_data:
                try:
                    if int(parsed_data[key]) != 200:
                        return False
                except:
                    pass
        cleaned = remove_fields(parsed_data)
        if not cleaned:
            return False
        if isinstance(cleaned, dict) and all(
            v in (None, "", [], {}, "null") for v in cleaned.values()
        ):
            return False
        return True

    if isinstance(parsed_data, list):
        return len(parsed_data) > 0
    if isinstance(parsed_data, (str, int, float, bool)):
        return str(parsed_data).strip().lower() not in ("", "null", "none", "false", "0")
    return False


def is_successful_telegram(r, parsed_data, raw_text):
    if r.status_code != 200:
        return False

    low_raw = (raw_text or "").strip().lower()
    if not low_raw or low_raw in ("null", "none", "false", "{}", "[]"):
        return False

    if parsed_data is None:
        return len(low_raw) > 5

    if isinstance(parsed_data, dict):
        if parsed_data.get("error"):
            return False
        if "success" in parsed_data and str(parsed_data["success"]).lower() == "false":
            return False
        non_empty = {k: v for k, v in parsed_data.items() if v not in (None, "", [], {})}
        return len(non_empty) > 0

    if isinstance(parsed_data, list):
        return len(parsed_data) > 0

    return bool(parsed_data)


async def is_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not FORCE_CHANNEL or FORCE_CHANNEL == "@your_channel_username":
        return True
    try:
        member = await context.bot.get_chat_member(FORCE_CHANNEL, update.effective_user.id)
        return member.status in ("member", "administrator", "creator")
    except Exception:
        print(f"[WARN] Could not verify membership in {FORCE_CHANNEL}")
        return True


async def require_join(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await is_member(update, context):
        return True
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("📢 Join Channel", url=FORCE_CHANNEL_URL)],
        [InlineKeyboardButton("✅ I Joined", callback_data="check_join")],
        [InlineKeyboardButton("⏭ Skip", callback_data="skip_join")]
    ])
    await update.message.reply_text(
        "📢 Please join our channel for updates & support!\n\n"
        "You can join now or tap Skip to continue using the bot.",
        reply_markup=keyboard
    )
    return False


async def schedule_delete(context, chat_id, message_id, delay=30):
    await asyncio.sleep(delay)
    try:
        await context.bot.delete_message(chat_id, message_id)
    except:
        pass


async def send_text_or_file(context, chat_id, text, edit_message=None):
    text = apply_branding(text)

    MAX_LEN = 3900
    if len(text) <= MAX_LEN:
        if edit_message:
            await edit_message.edit_text(text, parse_mode="Markdown")
        else:
            await context.bot.send_message(chat_id, text, parse_mode="Markdown")
        return edit_message

    bio = io.BytesIO(text.encode())
    bio.name = "response.txt"

    if edit_message:
        await edit_message.edit_text("📄 Response too long. Sending file.")

    await context.bot.send_document(chat_id=chat_id, document=bio)

# ---------- Access Control ----------

def get_user(uid):
    uid = str(uid)
    if uid not in USER_DATA:
        USER_DATA[uid] = {
            "free_left": FREE_SEARCHES,
            "expires_at": None,
            "plan_type": "none",
            "skipped_join": False,
            "waiting_for": None,
        }
        save_users()
    else:
        USER_DATA[uid].setdefault("free_left", 0)
        USER_DATA[uid].setdefault("skipped_join", False)
        USER_DATA[uid].setdefault("expires_at", None)
        USER_DATA[uid].setdefault("waiting_for", None)
        if "plan_type" not in USER_DATA[uid]:
            USER_DATA[uid]["plan_type"] = "unlimited" if USER_DATA[uid].get("expires_at") else "none"
        if USER_DATA[uid].get("plan_type") == "redeem" and USER_DATA[uid].get("free_left", 0) <= 0:
            USER_DATA[uid]["expires_at"] = None
            USER_DATA[uid]["plan_type"] = "none"
            save_users()
    return USER_DATA[uid]


def plan_active(user):
    exp = user.get("expires_at")
    if not exp:
        return False
    try:
        return datetime.fromisoformat(exp) > datetime.now()
    except:
        return False


def plan_days_left(user):
    exp = user.get("expires_at")
    if not exp:
        return 0
    try:
        delta = datetime.fromisoformat(exp) - datetime.now()
        if delta.total_seconds() <= 0:
            return 0
        return max(1, delta.days + (1 if delta.seconds > 0 else 0))
    except:
        return 0


def check_access(uid):
    user = get_user(uid)
    active = plan_active(user)
    ptype = user.get("plan_type", "none")

    if active and ptype == "unlimited":
        return True, "plan"

    if active and ptype == "redeem":
        if user.get("free_left", 0) > 0:
            return True, "redeem"
        user["expires_at"] = None
        user["plan_type"] = "none"
        save_users()
        return False, "none"

    if user.get("expires_at") and not active:
        return False, "expired"

    if user.get("free_left", 0) > 0:
        return True, "free"

    return False, "none"


def consume_search(uid):
    user = get_user(uid)
    if plan_active(user) and user.get("plan_type") == "unlimited":
        return
    if user.get("free_left", 0) > 0:
        user["free_left"] -= 1
        if user.get("plan_type") == "redeem" and user.get("free_left", 0) <= 0:
            user["expires_at"] = None
            user["plan_type"] = "none"
        save_users()

# ---------- Pricing Text ----------

def pricing_text():
    lines = ["💎 *Pricing Plans:*\n"]
    if not PRICING:
        lines.append("No plans available.")
    else:
        for p in PRICING:
            lines.append(f"• {p.get('days')} days access: {p.get('price')}rs")
    lines.append(f"\n📩 Contact {CONTACT_USERNAME} to buy access.")
    return "\n".join(lines)

# ---------- User Commands ----------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user

    if chat.type != "private":
        await update.message.reply_text("Commands:\n/num <number>\n/plans\n/purchase")
        return

    get_user(user.id)

    if not await require_join(update, context):
        return

    await update.message.reply_text(
        "Welcome!\n\n"
        "Use the buttons below or commands:\n"
        "/num <number> — lookup a phone number\n"
        "Send @username — lookup a Telegram user\n"
        "Send numeric ID — lookup a Telegram user\n"
        "/plans — pricing\n"
        "/status — your plan\n"
        "/purchase — purchase info\n\n" + pricing_text(),
        parse_mode="Markdown",
        reply_markup=MAIN_KEYBOARD,
    )


async def plans(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(pricing_text(), parse_mode="Markdown")


async def purchase(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private":
        return
    if PURCHASE_TEXT:
        await update.message.reply_text(PURCHASE_TEXT)
    else:
        await update.message.reply_text("ℹ️ Purchase info has not been set yet.")


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private":
        return
    user = get_user(update.effective_user.id)
    active = plan_active(user)
    ptype = user.get("plan_type", "none")

    lines = []
    if active and ptype == "unlimited":
        lines.append(f"✅ Unlimited plan active. Days remaining: {plan_days_left(user)}")
    elif active and ptype == "redeem":
        lines.append(f"✅ Redeem plan active. Days remaining: {plan_days_left(user)}")
        lines.append(f"🔎 Searches left: {user.get('free_left', 0)}")
        if user.get("free_left", 0) <= 0:
            lines.append("⚠️ No searches left on your redeem plan.")
    elif user.get("expires_at") and not active:
        lines.append("❌ Plan expired.")
    else:
        lines.append("ℹ️ No active plan.")

    if not (active and ptype == "redeem"):
        lines.append(f"🔎 Searches left: {user.get('free_left', 0)}")

    await update.message.reply_text("\n".join(lines))


async def redeem(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private":
        return
    uid = update.effective_user.id
    user = get_user(uid)
    code = context.args[0].strip() if context.args else None
    if not code:
        await update.message.reply_text("Usage: /redeem <code>")
        return

    code_data = CODES.get(code)
    if not code_data:
        await update.message.reply_text("❌ Invalid or expired redeem code.")
        return

    used_by = code_data.get("used_by", [])
    if str(uid) in used_by:
        await update.message.reply_text("⚠️ You have already redeemed this code.")
        return

    searches = int(code_data.get("searches", 0))
    days = int(code_data.get("days", 0))

    user["free_left"] = int(user.get("free_left", 0)) + searches

    if days > 0 and user["free_left"] > 0:
        if plan_active(user) and user.get("plan_type") == "unlimited":
            base = datetime.fromisoformat(user["expires_at"])
            new_exp = base + timedelta(days=days)
            user["expires_at"] = new_exp.isoformat()
        else:
            base = datetime.now()
            if plan_active(user) and user.get("plan_type") == "redeem":
                try:
                    base = datetime.fromisoformat(user["expires_at"])
                except:
                    base = datetime.now()
            new_exp = base + timedelta(days=days)
            user["expires_at"] = new_exp.isoformat()
            user["plan_type"] = "redeem"

    save_users()

    used_by.append(str(uid))
    code_data["used_by"] = used_by
    CODES[code] = code_data
    save_codes()

    msg = f"🎉 Code redeemed!\n+{searches} searches"
    if days > 0 and user.get("plan_type") in ("redeem", "unlimited"):
        msg += f"\n+{days} days validity"
        if user.get("expires_at"):
            msg += f"\nExpires: {datetime.fromisoformat(user['expires_at']).strftime('%Y-%m-%d')}"
        if user.get("plan_type") == "redeem":
            msg += "\n⚠️ Redeem validity is search-limited. Once searches reach 0, searching is blocked immediately."
    await update.message.reply_text(msg)

# ---------- User Picker Result Handler ----------

async def user_shared_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle the user-picker result (from the 🆔 Get User ID button)."""
    msg = update.message
    if not msg:
        return

    shared = getattr(msg, "users_shared", None) or getattr(msg, "user_shared", None)
    if not shared:
        return

    user_ids = getattr(shared, "user_ids", None)
    if not user_ids:
        single = getattr(shared, "user_id", None)
        user_ids = [single] if single is not None else []

    for uid in user_ids:
        if uid is None:
            continue
        lines = [f"🆔 User ID: `{uid}`"]
        try:
            chat = await context.bot.get_chat(uid)
            name = (chat.first_name or "")
            if getattr(chat, "last_name", None):
                name += " " + chat.last_name
            if name.strip():
                lines.append(f"👤 Name: {name.strip()}")
            if getattr(chat, "username", None):
                lines.append(f"🔗 Username: @{chat.username}")
        except Exception:
            pass
        await msg.reply_text("\n".join(lines), parse_mode="Markdown")

# ---------- Admin Commands ----------

async def admin_myid(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"Your Telegram ID: `{update.effective_user.id}`", parse_mode="Markdown")


async def admin_setpurchase(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    raw = update.message.text or ""
    parts = raw.split(None, 1)

    if len(parts) < 2 or not parts[1].strip():
        await update.message.reply_text(
            "Usage: /setpurchase <text>\n\n"
            "New lines are supported. Example:\n"
            "/setpurchase Plans:\n3 days - 30rs\n10 days - 50rs\nContact @mravnish3"
        )
        return

    global PURCHASE_TEXT
    PURCHASE_TEXT = parts[1]
    save_purchase()

    await update.message.reply_text("✅ Purchase info set:\n\n" + PURCHASE_TEXT)


async def admin_add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    args = context.args
    if len(args) < 2:
        await update.message.reply_text("Usage: /add <user_id> <days>")
        return
    try:
        target = str(int(args[0]))
        days = int(args[1])
        if days <= 0:
            raise ValueError
    except:
        await update.message.reply_text("Invalid arguments. Example: /add 123456789 10")
        return

    if target not in USER_DATA:
        USER_DATA[target] = {
            "free_left": FREE_SEARCHES,
            "expires_at": None,
            "plan_type": "none",
            "skipped_join": False,
            "waiting_for": None,
        }

    user = USER_DATA[target]
    base = datetime.now()

    if plan_active(user) and user.get("plan_type") == "unlimited":
        try:
            base = datetime.fromisoformat(user["expires_at"])
        except:
            base = datetime.now()

    new_exp = base + timedelta(days=days)
    user["expires_at"] = new_exp.isoformat()
    user["plan_type"] = "unlimited"
    save_users()

    await update.message.reply_text(
        f"✅ Added {days} days (unlimited) to user {target}.\nExpires: {new_exp.strftime('%Y-%m-%d %H:%M')}"
    )
    try:
        await context.bot.send_message(
            int(target),
            f"🎉 Your unlimited plan has been activated for {days} days!\nExpires on: {new_exp.strftime('%Y-%m-%d')}"
        )
    except:
        pass


async def admin_remove(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    args = context.args
    if len(args) < 1:
        await update.message.reply_text("Usage: /remove <user_id>")
        return
    target = str(args[0])
    if target in USER_DATA:
        USER_DATA[target]["expires_at"] = None
        USER_DATA[target]["plan_type"] = "none"
        save_users()
        await update.message.reply_text(f"✅ Plan removed for {target}.")
    else:
        await update.message.reply_text("User not found.")


async def admin_setprice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    args = context.args
    if len(args) < 2:
        await update.message.reply_text("Usage: /setprice <days> <price>")
        return
    try:
        days = int(args[0])
        price = int(args[1])
    except:
        await update.message.reply_text("Invalid arguments.")
        return

    found = False
    for p in PRICING:
        if p["days"] == days:
            p["price"] = price
            found = True
            break
    if not found:
        PRICING.append({"days": days, "price": price})
        PRICING.sort(key=lambda x: x["days"])

    save_pricing()
    await update.message.reply_text(
        f"✅ Updated pricing: {days} days = {price}rs\n\n" + pricing_text(),
        parse_mode="Markdown"
    )


async def admin_newcode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    args = context.args
    if len(args) < 3:
        await update.message.reply_text("Usage: /newcode <code> <searches> <days>")
        return
    code = args[0].strip()
    try:
        searches = int(args[1])
        days = int(args[2])
    except:
        await update.message.reply_text("Invalid arguments. Example: /newcode PROMO10 5 7")
        return

    CODES[code] = {"searches": searches, "days": days, "used_by": []}
    save_codes()
    await update.message.reply_text(
        f"✅ Created code `{code}`:\n• {searches} searches\n• {days} days validity (search-limited)",
        parse_mode="Markdown"
    )


async def admin_delcode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    args = context.args
    if len(args) < 1:
        await update.message.reply_text("Usage: /delcode <code>")
        return
    code = args[0].strip()
    if code in CODES:
        del CODES[code]
        save_codes()
        await update.message.reply_text(f"✅ Redeem code `{code}` invalidated and removed.", parse_mode="Markdown")
    else:
        await update.message.reply_text(f"❌ Code `{code}` not found.", parse_mode="Markdown")


async def admin_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    if not context.args:
        await update.message.reply_text("Usage: /broadcast <message>")
        return
    message = " ".join(context.args)
    sent, failed = 0, 0
    for uid in list(USER_DATA.keys()):
        try:
            await context.bot.send_message(int(uid), message)
            sent += 1
        except:
            failed += 1
        await asyncio.sleep(0.05)
    await update.message.reply_text(f"📢 Broadcast done.\nSent: {sent}\nFailed: {failed}")

# ---------- Number Lookup (old API) ----------

async def number_lookup(update, context, phone):
    chat = update.effective_chat
    uid = update.effective_user.id
    user = get_user(uid)

    if chat.type == "private" and not user.get("skipped_join"):
        if not await require_join(update, context):
            return

    allowed, reason = check_access(uid)
    if not allowed:
        if reason == "expired":
            await update.message.reply_text(
                "❌ Your plan is expired.\n\n" + pricing_text(),
                parse_mode="Markdown"
            )
        else:
            await update.message.reply_text(
                "❌ You have no searches left.\n\n" + pricing_text(),
                parse_mode="Markdown"
            )
        return

    msg = await update.message.reply_text("🔎 Searching number...")

    try:
        r = requests.get(
            NUM_API_URL,
            params={"key": NUM_API_KEY, "type": "mobile", "term": phone},
            headers={"User-Agent": "curl/8.5.0", "Accept": "*/*"},
            timeout=60
        )

        raw = r.text.strip()
        parsed = None
        try:
            parsed = r.json()
        except:
            parsed = None

        successful = is_successful_result(r, parsed, raw)

        if parsed is not None:
            cleaned = dedupe_json(remove_fields(parsed))
            pretty = "```json\n" + json.dumps(cleaned, indent=2, ensure_ascii=False) + "\n```"
            await send_text_or_file(context, msg.chat_id, pretty, msg)
        else:
            await send_text_or_file(context, msg.chat_id, raw, msg)

        if successful:
            consume_search(uid)

        if chat.type != "private":
            asyncio.create_task(schedule_delete(context, msg.chat_id, msg.message_id))
            asyncio.create_task(schedule_delete(context, update.message.chat_id, update.message.message_id))

    except Exception as e:
        await msg.edit_text(f"API error: {type(e).__name__}: {e}")

# ---------- Telegram User Lookup (new API) ----------

async def telegram_lookup(update, context, target):
    chat = update.effective_chat
    uid = update.effective_user.id
    user = get_user(uid)

    if chat.type == "private" and not user.get("skipped_join"):
        if not await require_join(update, context):
            return

    allowed, reason = check_access(uid)
    if not allowed:
        if reason == "expired":
            await update.message.reply_text(
                "❌ Your plan is expired.\n\n" + pricing_text(),
                parse_mode="Markdown"
            )
        else:
            await update.message.reply_text(
                "❌ You have no searches left.\n\n" + pricing_text(),
                parse_mode="Markdown"
            )
        return

    msg = await update.message.reply_text("🔎 Searching Telegram user...")

    try:
        r = requests.get(
            TELE_API_URL,
            params={"number": target},
            headers={"User-Agent": "curl/8.5.0", "Accept": "*/*"},
            timeout=60
        )

        raw = r.text.strip()
        parsed = None
        try:
            parsed = r.json()
        except:
            parsed = None

        successful = is_successful_telegram(r, parsed, raw)

        if parsed is not None:
            cleaned = dedupe_json(remove_fields(parsed))
            pretty = "```json\n" + json.dumps(cleaned, indent=2, ensure_ascii=False) + "\n```"
            await send_text_or_file(context, msg.chat_id, pretty, msg)
        else:
            await send_text_or_file(context, msg.chat_id, raw, msg)

        if successful:
            consume_search(uid)

        if chat.type != "private":
            asyncio.create_task(schedule_delete(context, msg.chat_id, msg.message_id))
            asyncio.create_task(schedule_delete(context, update.message.chat_id, update.message.message_id))

    except Exception as e:
        await msg.edit_text(f"API error: {type(e).__name__}: {e}")

# ---------- /num command ----------

async def num(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = " ".join(context.args) if context.args else None
    if not text:
        await update.message.reply_text("Usage: /num 9876543210")
        return
    phone = normalize_phone(text)
    if not phone:
        await update.message.reply_text(
            "❌ Invalid number format.\nExamples:\n"
            "+91 95809 36197\n+919580936197\n919580936197\n95809 36197\n9580936197"
        )
        return
    await number_lookup(update, context, phone)

# ---------- Auto Detect + buttons ----------

async def auto_number(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    text = (msg.text or "").strip()
    uid = update.effective_user.id
    user = get_user(uid)

    # --- Button: Number Info ---
    if text == "📱 Number Info":
        user["waiting_for"] = "number"
        save_users()
        await msg.reply_text("📱 Send me a phone number (e.g. 9876543210 or +91 98765 43210).")
        return

    # --- Button: TelegramUser Info ---
    if text == "👤 TelegramUser Info":
        user["waiting_for"] = "telegram"
        save_users()
        await msg.reply_text(
            "👤 Send me a Telegram @username (e.g. @mravnish3) or a numeric user ID."
        )
        return

    # --- Button: Get User ID (picker button — text may or may not come through) ---
    if text == "🆔 Get User ID":
        return

    # --- Consume waiting_for state (one-shot) ---
    waiting = user.get("waiting_for")
    if waiting:
        user["waiting_for"] = None
        save_users()

    if waiting == "number":
        phone = normalize_phone(text)
        if not phone:
            await msg.reply_text(
                "❌ Invalid number format.\nExamples:\n"
                "+91 95809 36197\n919580936197\n9580936197"
            )
            return
        await number_lookup(update, context, phone)
        return

    if waiting == "telegram":
        target = normalize_telegram_target(text)
        if not target:
            await msg.reply_text(
                "❌ Invalid target.\n"
                "Send a Telegram @username (e.g. @mravnish3)\n"
                "or a numeric user ID."
            )
            return
        await telegram_lookup(update, context, target)
        return

    # --- Auto-detect fallback ---
    if text.startswith("@"):
        target = normalize_telegram_target(text)
        if target:
            await telegram_lookup(update, context, target)
        return

    phone = normalize_phone(text)
    if phone:
        await number_lookup(update, context, phone)
        return

# ---------- Callback for Join / Skip ----------

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    uid = update.effective_user.id

    if query.data == "check_join":
        if await is_member(update, context):
            await query.message.edit_text("✅ Verified! You can now use the bot.\nType /num or send a number.")
        else:
            await query.message.edit_text("❌ You haven't joined the channel yet. Please join and try again.")

    elif query.data == "skip_join":
        user = get_user(uid)
        user["skipped_join"] = True
        save_users()
        await query.message.edit_text(
            "⏭ You skipped joining the channel.\n\n"
            "You can now use the bot:\n"
            "/num <number>\n"
            "/plans\n"
            "/status"
        )

# ---------- Run ----------

def main():
    load_all()

    app = ApplicationBuilder().token(TOKEN).build()

    # User handlers
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("plans", plans))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("num", num))
    app.add_handler(CommandHandler("redeem", redeem))
    app.add_handler(CommandHandler("purchase", purchase))

    # Admin handlers
    app.add_handler(CommandHandler("myid", admin_myid))
    app.add_handler(CommandHandler("add", admin_add))
    app.add_handler(CommandHandler("remove", admin_remove))
    app.add_handler(CommandHandler("setprice", admin_setprice))
    app.add_handler(CommandHandler("newcode", admin_newcode))
    app.add_handler(CommandHandler("delcode", admin_delcode))
    app.add_handler(CommandHandler("broadcast", admin_broadcast))
    app.add_handler(CommandHandler("setpurchase", admin_setpurchase))

    # User-picker result handler (from 🆔 Get User ID button)
    try:
        user_shared_filter = filters.StatusUpdate.USER_SHARED
    except AttributeError:
        user_shared_filter = filters.UpdateFilter(
            lambda u: u.message and (
                getattr(u.message, "users_shared", None) is not None
                or getattr(u.message, "user_shared", None) is not None
            )
        )
    app.add_handler(MessageHandler(user_shared_filter, user_shared_handler))

    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, auto_number))
    app.add_handler(CallbackQueryHandler(button_handler))

    print(f"Starting webhook server on 0.0.0.0:{PORT}")
    print(f"Webhook URL: {WEBHOOK_URL}")

    app.run_webhook(
        listen="0.0.0.0",
        port=PORT,
        url_path=WEBHOOK_PATH,
        webhook_url=WEBHOOK_URL,
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()