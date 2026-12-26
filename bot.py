import requests
import json
import io
import asyncio
import os
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters

# ===== CONFIG =====
TOKEN = os.environ.get("TOKEN", "9084266926:AAFsLCsso8KHeZzubSrYMwLbQcPB_n278JM")

NUM_API_URL = "http://uersxinfo.in/api"
NUM_API_KEY = "freeapidemo"

FREE_CREDITS = 5
# ==================

# ===== WEBHOOK / RAILWAY CONFIG =====
PORT = int(os.environ.get("PORT", 8080))
RAILWAY_DOMAIN = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "")
WEBHOOK_PATH = "webhook"

if RAILWAY_DOMAIN:
    WEBHOOK_URL = f"https://{RAILWAY_DOMAIN}/{WEBHOOK_PATH}"
else:
    WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "")
# ====================================

USER_CREDITS = {}

# Fields to remove from API response before sending
FIELDS_TO_REMOVE = {
    "key_details",
    "developer",
    "success",
    "status_code",
    "http_status",
    "owner",
}

# ---------- Helpers ----------

def remove_fields(data):
    """Recursively remove unwanted fields from dict/list."""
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
    """Remove duplicate entries in lists recursively."""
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


# ---------- Commands ----------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    chat = update.effective_chat
    user = update.effective_user

    if chat.type != "private":
        await update.message.reply_text(
            "Commands:\n"
            "/num <number>"
        )
        return

    if user.id not in USER_CREDITS:
        USER_CREDITS[user.id] = FREE_CREDITS

    await update.message.reply_text(
        f"Welcome!\n\nCredits: {USER_CREDITS[user.id]}\n\n"
        "Commands:\n"
        "/num <number>\n"
        "/credits"
    )


async def credits(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if update.effective_chat.type != "private":
        return

    await update.message.reply_text(
        f"💳 Credits: {USER_CREDITS.get(update.effective_user.id, 0)}"
    )


# ---------- Number Lookup ----------

async def number_lookup(update, context, phone):

    chat = update.effective_chat

    if chat.type == "private":
        if USER_CREDITS.get(update.effective_user.id, 0) <= 0:
            await update.message.reply_text("⛔ No credits left")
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

        if chat.type == "private":
            USER_CREDITS[update.effective_user.id] -= 1

        if chat.type != "private":
            asyncio.create_task(schedule_delete(context, msg.chat_id, msg.message_id))
            asyncio.create_task(schedule_delete(context, update.message.chat_id, update.message.message_id))

    except:
        await msg.edit_text("API error")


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


# ---------- Run ----------

def main():

    if not WEBHOOK_URL:
        raise RuntimeError(
            "WEBHOOK_URL not set. On Railway, set RAILWAY_PUBLIC_DOMAIN "
            "(auto-provided) or manually set WEBHOOK_URL."
        )

    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("credits", credits))
    app.add_handler(CommandHandler("num", num))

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