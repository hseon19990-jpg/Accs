import os
import asyncio
import random
import io

from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

import innertube
import cookie_parser
import store

OWNER_ID = int(os.environ["OWNER_CHAT_ID"])
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]

# حالة المحادثة لكل مستخدم: None / "wait_proxy" / "wait_cookie" / "wait_target"
user_state = {}


def menu_keyboard():
    kb = [
        [InlineKeyboardButton("🌐 إضافة / تغيير البروكسي", callback_data="menu_proxy")],
        [InlineKeyboardButton("🍪 إضافة كوكيز حساب (واحد أو أكثر)", callback_data="menu_cookie")],
        [InlineKeyboardButton("🚀 اشتراك في قناة", callback_data="menu_subscribe")],
        [InlineKeyboardButton("📊 عرض الحسابات والإعدادات", callback_data="menu_status")],
        [InlineKeyboardButton("🧹 مسح كل الحسابات", callback_data="menu_clear")],
        [InlineKeyboardButton("📤 تصدير نسخة Base64", callback_data="menu_export")],
    ]
    return InlineKeyboardMarkup(kb)


def cancel_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("❌ إلغاء", callback_data="menu_cancel")]
    ])


async def show_menu(update: Update, text="القائمة الرئيسية:"):
    if update.callback_query:
        await update.callback_query.message.edit_text(text, reply_markup=menu_keyboard())
    else:
        await update.message.reply_text(text, reply_markup=menu_keyboard())


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != OWNER_ID:
        return
    user_state[OWNER_ID] = None
    cfg = store.load_config()
    accs = store.load_accounts()
    await update.message.reply_text(
        f"أهلاً 👋\n"
        f"الحسابات المحفوظة: {len(accs)}\n"
        f"البروكسي: {'✅ مفعل' if cfg['proxy_url'] else '❌ غير مفعل'}\n\n"
        f"اختر من الأزرار:",
        reply_markup=menu_keyboard(),
    )


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query.from_user.id != OWNER_ID:
        await query.answer("غير مصرح", show_alert=True)
        return
    await query.answer()
    data = query.data

    if data == "menu_proxy":
        user_state[OWNER_ID] = "wait_proxy"
        await query.message.edit_text(
            "أرسل رابط البروكسي السكني بالصيغة:\n"
            "`http://user:pass@host:port`\n"
            "أو `socks5://user:pass@host:port`\n\n"
            "(أرسل `مسح` لحذف البروكسي الحالي)",
            reply_markup=cancel_keyboard(),
            parse_mode="Markdown",
        )

    elif data == "menu_cookie":
        user_state[OWNER_ID] = "wait_cookie"
        await query.message.edit_text(
            "أرسل كوكيز الحساب بأي صيغة:\n"
            "1) نص عادي: `SID=...; HSID=...; SAPISID=...`\n"
            "2) ملف `cookies.txt` (ارفعه كملف)\n"
            "3) JSON (حساب واحد أو مصفوفة حسابات)\n\n"
            "تقدر تكرر العملية لإضافة أكثر من حساب.",
            reply_markup=cancel_keyboard(),
        )

    elif data == "menu_subscribe":
        user_state[OWNER_ID] = "wait_target"
        await query.message.edit_text(
            "أرسل رابط القناة أو `@handle` أو `UC...`:",
            reply_markup=cancel_keyboard(),
        )

    elif data == "menu_status":
        user_state[OWNER_ID] = None
        cfg = store.load_config()
        accs = store.load_accounts()
        lines = [f"📊 الحسابات: {len(accs)}"]
        for i, a in enumerate(accs, start=1):
            lines.append(f"- حساب {i}: authuser={a.get('authuser', '0')}")
        lines.append(f"\n🌐 البروكسي: {cfg['proxy_url'] if cfg['proxy_url'] else 'غير مفعل'}")
        await query.message.edit_text("\n".join(lines), reply_markup=menu_keyboard())

    elif data == "menu_clear":
        store.clear_accounts()
        await query.message.edit_text("✅ تم مسح كل الحسابات.", reply_markup=menu_keyboard())

    elif data == "menu_export":
        b64 = store.export_accounts_b64()
        if len(b64) > 3500:
            bio = io.BytesIO(b64.encode("utf-8"))
            bio.name = "accounts_b64.txt"
            await query.message.reply_document(document=bio, caption="نسخة Base64 للحسابات")
            await query.message.edit_text("تم التصدير كملف ✅", reply_markup=menu_keyboard())
        else:
            await query.message.edit_text(
                f"`{b64}`\n\nانسخها إلى `ACCOUNTS_COOKIES_B64`",
                reply_markup=menu_keyboard(),
                parse_mode="Markdown",
            )

    elif data == "menu_cancel":
        user_state[OWNER_ID] = None
        await query.message.edit_text("تم الإلغاء.", reply_markup=menu_keyboard())


async def handle_proxy_input(update: Update, text: str):
    if text.strip().lower() in ("مسح", "حذف", "none", "-", "clear"):
        store.save_config({"proxy_url": ""})
        await update.message.reply_text("✅ تم مسح البروكسي.")
        return

    t = text.strip()
    if not (t.startswith("http://") or t.startswith("https://") or t.startswith("socks5://")):
        await update.message.reply_text("❌ صيغة غير صحيحة. لازم يبدأ بـ http:// أو socks5://")
        return

    store.save_config({"proxy_url": t})
    await update.message.reply_text("✅ تم حفظ البروكسي السكني بنجاح.")


async def handle_cookie_input(update: Update, raw_text: str):
    try:
        accounts = cookie_parser.parse_cookies_input(raw_text)
    except Exception as e:
        await update.message.reply_text(f"❌ خطأ بالكوكيز: {e}")
        return

    added, skipped, total = store.add_accounts(accounts)
    await update.message.reply_text(
        f"✅ تمت الإضافة: {added} حساب\n"
        f"⏭ تم تخطي (مكرر/ناقص): {skipped}\n"
        f"📊 المجموع الحالي: {total} حساب"
    )


async def run_subscription(update: Update, target: str):
    cfg = store.load_config()
    proxy_url = cfg.get("proxy_url") or None
    accs = store.load_accounts()

    if not accs:
        await update.message.reply_text("❌ لا توجد حسابات مضافة. أضف كوكيز أولاً.")
        return

    await update.message.reply_text(f"⏳ جاري تحديد القناة ({target})...")
    try:
        channel_id = await asyncio.to_thread(innertube.resolve_channel_id, target, proxy_url)
    except Exception as e:
        await update.message.reply_text(f"❌ تعذر تحديد القناة: {e}")
        return

    await update.message.reply_text(
        f"🎯 Channel ID: {channel_id}\n⏳ جاري الاشتراك عبر {len(accs)} حساب..."
    )

    async def run_one(idx, acc):
        await asyncio.sleep(random.uniform(1.0, 3.0))
        return idx, await asyncio.to_thread(
            innertube.subscribe_account, acc, channel_id, proxy_url
        )

    results = await asyncio.gather(
        *(run_one(i, acc) for i, acc in enumerate(accs, start=1))
    )

    lines = []
    for idx, (ok, status, preview) in results:
        icon = "✅" if ok else "❌"
        lines.append(f"{icon} حساب {idx} | HTTP {status}\n{preview[:100]}")

    # تقسيم الرسالة إذا طويلة
    chunk = ""
    for line in lines:
        if len(chunk) + len(line) + 2 > 3900:
            await update.message.reply_text(chunk)
            chunk = ""
        chunk += line + "\n\n"
    if chunk:
        await update.message.reply_text(chunk)


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != OWNER_ID:
        return

    state = user_state.get(OWNER_ID)
    text = update.message.text or ""

    # أوامر مباشرة
    if text.startswith("/subscribe"):
        parts = text.split(maxsplit=1)
        if len(parts) < 2:
            await update.message.reply_text("الاستخدام: /subscribe UC... أو @handle أو رابط")
            return
        await run_subscription(update, parts[1].strip())
        return

    if text.startswith("/menu") or text.startswith("/start"):
        await start_cmd(update, context)
        return

    if state == "wait_proxy":
        user_state[OWNER_ID] = None
        await handle_proxy_input(update, text)
        await show_menu(update, "القائمة الرئيسية:")

    elif state == "wait_cookie":
        user_state[OWNER_ID] = None
        await handle_cookie_input(update, text)
        await show_menu(update, "القائمة الرئيسية:")

    elif state == "wait_target":
        user_state[OWNER_ID] = None
        await run_subscription(update, text.strip())
        await show_menu(update, "القائمة الرئيسية:")

    else:
        await update.message.reply_text(
            "استخدم /menu لعرض الأزرار، أو /subscribe <رابط القناة>"
        )


async def on_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != OWNER_ID:
        return

    state = user_state.get(OWNER_ID)
    doc = update.message.document

    if state != "wait_cookie":
        await update.message.reply_text("اضغط زر إضافة كوكيز أولاً ثم ارفع الملف.")
        return

    try:
        file = await doc.get_file()
        content = await file.download_as_bytearray()
        raw_text = content.decode("utf-8", errors="ignore")
    except Exception as e:
        await update.message.reply_text(f"❌ تعذر قراءة الملف: {e}")
        return

    user_state[OWNER_ID] = None
    await handle_cookie_input(update, raw_text)
    await show_menu(update, "القائمة الرئيسية:")


def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("menu", start_cmd))
    app.add_handler(CommandHandler("subscribe", on_text))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.Document.ALL, on_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.run_polling()


if __name__ == "__main__":
    main()
