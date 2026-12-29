import os
import base64
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

SCOPES = ["https://www.googleapis.com/auth/youtube.force-ssl"]
TOKEN_FILE = "token.json"

OWNER_ID = int(os.environ["OWNER_CHAT_ID"])
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]


def ensure_token_file():
    """Decode token.json from base64 env var if not on disk."""
    if os.path.exists(TOKEN_FILE):
        return
    b64 = os.environ.get("GOOGLE_TOKEN_B64")
    if not b64:
        raise RuntimeError("GOOGLE_TOKEN_B64 missing and no token.json found")
    with open(TOKEN_FILE, "wb") as f:
        f.write(base64.b64decode(b64))


def get_youtube():
    ensure_token_file()
    creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            raise RuntimeError("Token invalid, re-run auth.py locally")

    return build("youtube", "v3", credentials=creds)


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != OWNER_ID:
        return
    await update.message.reply_text(
        "البوت شغال ✅\n"
        "الأمر: /subscribe UCxxxxxxxxxxxxxxxxxxxxxx"
    )


async def subscribe_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != OWNER_ID:
        return

    if len(context.args) != 1:
        await update.message.reply_text(
            "الاستخدام: /subscribe UCxxxxxxxxxxxxxxxxxxxxxx"
        )
        return

    channel_id = context.args[0].strip()

    if not channel_id.startswith("UC") or len(channel_id) < 20:
        await update.message.reply_text(
            "❌ لازم Channel ID صحيح يبدأ بـ UC"
        )
        return

    try:
        youtube = get_youtube()
        resp = youtube.subscriptions().insert(
            part="snippet",
            body={
                "snippet": {
                    "resourceId": {
                        "kind": "youtube#channel",
                        "channelId": channel_id,
                    }
                }
            },
        ).execute()

        title = resp["snippet"]["title"]
        await update.message.reply_text(f"✅ تم الاشتراك: {title}")

    except Exception as e:
        await update.message.reply_text(f"❌ خطأ: {e}")


def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("subscribe", subscribe_cmd))
    app.run_polling()


if __name__ == "__main__":
    main()
