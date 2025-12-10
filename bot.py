#!/usr/bin/env python3
"""
Ncrypto Telegram Bot
Features:
- Delete original plaintext messages in groups and repost encoded (ncrypto)
- /decode and (ncrypto) commands: when REPLIED to an encoded message, send a private decoded
  message to the requester for 30 seconds then delete it.
- Keeps only encoded messages in groups (privacy-first)
"""

import os
import asyncio
import logging
from telegram import Update, Bot, Message
from telegram.ext import (
    ApplicationBuilder,
    ContextTypes,
    MessageHandler,
    CommandHandler,
    filters,
)
from typing import Optional

# Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Ncrypto maps
ENC_MAP_FROM = "aeiouAEIOU"
ENC_MAP_TO   = "1234512345"
DEC_MAP_FROM = "12345"
DEC_MAP_TO   = "aeiou"

TRANSLATE_ENC = str.maketrans(ENC_MAP_FROM, ENC_MAP_TO)
TRANSLATE_DEC = str.maketrans(DEC_MAP_FROM, DEC_MAP_TO)

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("Please set TELEGRAM_BOT_TOKEN environment variable")

# Helpers
def is_looks_encoded(text: Optional[str]) -> bool:
    if not text:
        return False
    # If message contains digits 1-5, likely encoded (we treat this as encoded)
    return any(ch in text for ch in "12345")

def encode_ncrypto(text: str) -> str:
    return text.translate(TRANSLATE_ENC)

def decode_ncrypto(text: str) -> str:
    return text.translate(TRANSLATE_DEC)

async def send_private_temporary(bot: Bot, user_id: int, text: str, lifetime: int = 30):
    """
    Send text privately to user_id and delete the message after lifetime seconds.
    """
    try:
        sent = await bot.send_message(chat_id=user_id, text=f"🔓 {text}")
    except Exception as e:
        logger.warning("Failed to send private message to %s: %s", user_id, e)
        return
    await asyncio.sleep(lifetime)
    try:
        await sent.delete()
    except Exception:
        pass

# Handlers
async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if not msg or not msg.text:
        return

    # Ignore messages from bots
    if msg.from_user and msg.from_user.is_bot:
        return

    text = msg.text

    # If it appears already encoded (contains digits 1-5), do nothing
    if is_looks_encoded(text):
        return

    # Encode
    encoded = encode_ncrypto(text)

    # Delete original if possible (privacy-first)
    try:
        # delete original
        await msg.delete()
    except Exception as e:
        # Could be missing permissions. Log and still send encoded as a reply (fallback)
        logger.info("Couldn't delete message: %s", e)

    # Send encoded message to the same chat; don't forward original text
    try:
        await context.bot.send_message(chat_id=update.effective_chat.id, text=encoded)
    except Exception as e:
        logger.exception("Failed to send encoded message: %s", e)

async def decode_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    /decode when replied to an encoded message -> bot sends private decrypted text to the requester for 30 sec.
    Also accept text "(ncrypto)" as command when replying.
    """
    msg = update.effective_message
    user = msg.from_user
    if not msg.reply_to_message or not msg.reply_to_message.text:
        await msg.reply_text("Please reply to an encoded message and use /decode or (ncrypto).")
        return

    target_text = msg.reply_to_message.text

    # If the replied message is not encoded (no digits 1-5), refuse
    if not is_looks_encoded(target_text):
        await msg.reply_text("That message doesn't look like an encoded (ncrypto) message.")
        return

    decrypted = decode_ncrypto(target_text)

    # Send private message with the decrypted content and auto-delete it after 30 seconds
    await msg.delete()  # remove the user's decode command in group for privacy
    await send_private_temporary(context.bot, user.id, decrypted, lifetime=30)

async def plain_text_trigger(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Support user replying with "(ncrypto)" text as a trigger (not a slash command).
    If the user replies with text equal to "(ncrypto)" (case-insensitive), treat as decode command.
    """
    msg = update.effective_message
    if not msg or not msg.text:
        return
    text = msg.text.strip().lower()
    if text != "(ncrypto)":
        return
    # Reuse decode handler logic
    await decode_command(update, context)

# Main
def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    # Handle regular text messages (non-commands)
    text_filter = filters.TEXT & ~filters.COMMAND
    app.add_handler(MessageHandler(text_filter, handle_text))

    # Handle decode command
    app.add_handler(CommandHandler("decode", decode_command))

    # Handle "(ncrypto)" reply as decode trigger
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, plain_text_trigger))

    # Run the bot
    logger.info("Starting bot...")
    app.run_polling()

if __name__ == "__main__":
    main()
