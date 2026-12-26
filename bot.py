import requests
import json
import io
import asyncio
from datetime import datetime
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters

# ===== CONFIG =====
TOKEN = "9238125372:AAFICoHsZmTK07ENkRpVyPGvCK1BVQ9XfqU"

NUM_API_URL = "http://uersxinfo.in/api"
NUM_API_KEY = "freeapidemo"

FREE_SEARCHES = 3
ADMIN_ID = 5740436288 # <-- PUT YOUR TELEGRAM NUMERIC USER ID HERE
CONTACT_USERNAME = "@mravnish3"

# ===== WEBHOOK / RAILWAY CONFIG =====
PORT = 8080
RAILWAY_DOMAIN = "render-production-6d90df63.up.railway.app"  # <-- REPLACE WITH YOUR RAILWAY DOMAIN
WEBHOOK_PATH = "webhook"
WEBHOOK_URL = f"https://{RAILWAY_DOMAIN}/{WEBHOOK_PATH}"
# ====================================

# ===== PERSISTENCE FILES =====
USERS_FILE = "users.json"
PRICING_FILE = "pricing.json"

DEFAULT_PRICING = [
    {"days": 3, "price": 30},
    {"days": 10, "price": 50},
    {"days": 28, "price": 70},
]

# Runtime storage
USER_DATA = {}   # {user_id: {"free_left": 3, "plan_days": 0, "expires_at": iso_str or None}}
PRICING = []

# Fields to remove from API response before sending
FIELDS_TO_REMOVE = {
    "key_details",
    "developer",
    "success",
    "status_code",
    "http_status",
    "owner",
}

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
    global USER_DATA, PRICING
    USER_DATA = load_json(USERS_FILE, {})
    pricing = load_json(PRICING_FILE, None)
    PRICING = pricing if isinstance(pricing, list) and pricing else DEFAULT_PRICING
    save_json(PRICING_FILE, PRICING)

def save_users():
    save_json(USERS_FILE, USER_DATA)

def save_pricing():
    save_json(PRICING_FILE, PRICING)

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


async def schedule_delete(context, chat_id, message_id, delay=30):
    await asyncio.sleep(delay)
    try:
        await context.bot.delete_message(chat_id, message_id)
    except:
        pass


async def send_text_or_file(context, chat_id, text, edit_message=None):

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
        USER_DATA[uid] = {"free_left": FREE_SEARCHES, "plan_days": 0, "expires_at": None}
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
    """Return (allowed, reason). reason: 'free' | 'plan' | 'expired' | 'none'."""
    user = get_user(uid)
    if plan_active(user):
        return True, "plan"
    if user.get("expires_at") and not plan_active(user):
        return False, "expired"
    if user.get("free_left", 0) > 0:
        return True, "free"
    return False, "none"

def consume_search(uid):
    user = get_user(uid)
    if plan_active(user):
        return
    if user.get("free_left", 0) > 0:
        user["free_left"] -= 1
        save_users()

# ---------- Pricing Text ----------

def pricing_text():
    lines = ["💎 *Pricing Plans:*\n"]
    for p in PRICING:
        days = p.get("days")
        price = p.get("price")
        lines.append(f"• {days} days access: {price}rs")
    lines.append(f"\n📩 Contact {CONTACT_USERNAME} to buy access.")
    return "\n".join(lines)

# ---------- Commands ----------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    chat = update.effective_chat
    user = update.effective_user

    if chat.type != "private":
        await update.message.reply_text(
            "Commands:\n"
            "/num <number>\n"
            "/plans"
        )
        return

    get_user(user.id)
    await update.message.reply_text(
        "Welcome!\n\n"
        "Commands:\n"
        "/num <number>\n"
        "/plans\n\n" + pricing_text(),
        parse_mode="Markdown"
    )


async def plans(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(pricing_text(), parse_mode="Markdown")


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != "private":
        return
    user = get_user(update.effective_user.id)
    if plan_active(user):
        left = plan_days_left(user)
        msg = f"✅ Your plan is active.\nDays remaining: {left}"
    elif user.get("expires_at") and not plan_active(user):
        msg = "❌ Your plan is expired."
    elif user.get("free_left", 0) > 0:
        msg = f"🆓 Free searches left: {user['free_left']}"
    else:
        msg = "❌ No active plan. Type /plans to buy access."
    await update.message.reply_text(msg)

# ---------- Admin Commands ----------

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
        await update.message.reply_text("Invalid arguments.")
        return

    if target not in USER_DATA:
        USER_DATA[target] = {"free_left": FREE_SEARCHES, "plan_days": 0, "expires_at": None}

    # If user already has active plan, extend from current expiry
    user = USER_DATA[target]
    base = datetime.now()
    if plan_active(user):
        try:
            base = datetime.fromisoformat(user["expires_at"])
        except:
            pass
    new_exp = base + __import__("datetime").timedelta(days=days)
    user["expires_at"] = new_exp.isoformat()
    user["plan_days"] = plan_days_left(user)
    save_users()

    await update.message.reply_text(
        f"✅ Added {days} days to user {target}.\nExpires: {new_exp.strftime('%Y-%m-%d %H:%M')}"
    )
    try:
        await context.bot.send_message(
            int(target),
            f"🎉 Your plan has been activated for {days} days!\nExpires on: {new_exp.strftime('%Y-%m-%d')}"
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
        USER_DATA[target]["plan_days"] = 0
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

# ---------- Number Lookup ----------

async def number_lookup(update, context, phone):

    chat = update.effective_chat
    uid = update.effective_user.id

    allowed, reason = check_access(uid)
    if not allowed:
        if reason == "expired":
            await update.message.reply_text(
                "❌ Your plan is expired.\n\n" + pricing_text(),
                parse_mode="Markdown"
            )
        else:
            await update.message.reply_text(
                "❌ You have no free searches left.\n\n" + pricing_text(),
                parse_mode="Markdown"
            )
        return

    msg = await update.message.reply_text("🔎 Searching...")

    try:

        r = requests.get(
            NUM_API_URL,
            params={
                "key": NUM_API_KEY,
                "type": "mobile",
                "term": phone
            },
            headers={
                "User-Agent": "curl/8.5.0",
                "Accept": "*/*"
            },
            timeout=60
        )

        raw = r.text.strip()

        try:
            data = r.json()

            data = remove_fields(data)
            data = dedupe_json(data)

            pretty = "```json\n" + json.dumps(data, indent=2, ensure_ascii=False) + "\n```"

            await send_text_or_file(context, msg.chat_id, pretty, msg)

        except:
            await send_text_or_file(context, msg.chat_id, raw, msg)

        consume_search(uid)

        if chat.type != "private":
            asyncio.create_task(schedule_delete(context, msg.chat_id, msg.message_id))
            asyncio.create_task(schedule_delete(context, update.message.chat_id, update.message.message_id))

    except Exception as e:
        await msg.edit_text(f"API error: {type(e).__name__}: {e}")


async def num(update: Update, context: ContextTypes.DEFAULT_TYPE):

    phone = context.args[0] if context.args else None

    if not phone:
        await update.message.reply_text("Usage: /num 9876543210")
        return

    await number_lookup(update, context, phone)


# ---------- Auto Detect Number ----------

async def auto_number(update: Update, context: ContextTypes.DEFAULT_TYPE):

    text = update.message.text.strip()

    if text.isdigit() and len(text) == 10:
        await number_lookup(update, context, text)


# ---------- Daily Expiry Checker (optional background) ----------

async def expiry_watcher(app):
    while True:
        await asyncio.sleep(3600)  # every hour
        changed = False
        for uid, user in USER_DATA.items():
            if user.get("expires_at") and not plan_active(user):
                user["plan_days"] = 0
                changed = True
        if changed:
            save_users()


# ---------- Run ----------

def main():

    load_all()

    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("plans", plans))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("num", num))

    # Admin commands
    app.add_handler(CommandHandler("add", admin_add))
    app.add_handler(CommandHandler("remove", admin_remove))
    app.add_handler(CommandHandler("setprice", admin_setprice))

    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, auto_number))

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