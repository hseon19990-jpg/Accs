import os
import asyncio
import random
import io
import re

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
RAILWAY_PUBLIC_DOMAIN = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()

user_state = {}
pending = {}

AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def is_owner(user_id):
    return int(user_id) == OWNER_ID


def is_authorized(user_id):
    uid = int(user_id)
    if uid == OWNER_ID:
        return True
    return uid in store.load_admins()


def parse_int(text: str) -> int:
    t = text.strip().translate(AR_DIGITS)
    if not re.fullmatch(r"\d+", t):
        raise ValueError("رقم غير صحيح")
    return int(t)


def parse_duration(text: str) -> int:
    t = text.strip().lower().translate(AR_DIGITS).replace(" ", "")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(month|mo|m|h|s|d|س|د|ث|ي|ش)", t)
    if not m:
        raise ValueError("صيغة وقت غير صحيحة")

    num = float(m.group(1))
    unit = m.group(2)

    factors = {
        "s": 1, "ث": 1,
        "m": 60, "د": 60,
        "h": 3600, "س": 3600,
        "d": 86400, "ي": 86400,
        "mo": 30 * 86400,
        "month": 30 * 86400,
        "ش": 30 * 86400,
    }
    return int(num * factors[unit])


def main_menu_keyboard():
    kb = [
        [InlineKeyboardButton("👥 الحسابات", callback_data="menu_accounts")],
        [InlineKeyboardButton("⏱ المؤقت والفرق", callback_data="menu_timer")],
        [InlineKeyboardButton("👤 إدارة الأدمن", callback_data="menu_admin")],
        [InlineKeyboardButton("🌐 إضافة / تغيير البروكسي", callback_data="menu_proxy")],
        [InlineKeyboardButton("🍪 إضافة كوكيز حساب", callback_data="menu_cookie")],
        [InlineKeyboardButton("📱 كيف أجيب الكوكيز؟", callback_data="menu_guide")],
        [InlineKeyboardButton("📊 عرض الحسابات والإعدادات", callback_data="menu_status")],
        [InlineKeyboardButton("🧹 مسح كل الحسابات", callback_data="menu_clear")],
        [InlineKeyboardButton("📤 تصدير نسخة Base64", callback_data="menu_export")],
    ]
    return InlineKeyboardMarkup(kb)


def admin_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ إضافة أدمن", callback_data="admin_add")],
        [InlineKeyboardButton("➖ حذف أدمن", callback_data="admin_remove")],
        [InlineKeyboardButton("📋 عرض الأدمنية", callback_data="admin_list")],
        [InlineKeyboardButton("🔙 رجوع", callback_data="menu_back")],
    ])


def accounts_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👍 لايك", callback_data="op_like")],
        [InlineKeyboardButton("🔔 اشتراك", callback_data="op_subscribe")],
        [InlineKeyboardButton("👁 مشاهدة", callback_data="op_watch")],
        [InlineKeyboardButton("🔙 رجوع", callback_data="menu_back")],
    ])


def timer_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⏱ وقت اللايك", callback_data="timer_like")],
        [InlineKeyboardButton("⏱ وقت المشاهدة", callback_data="timer_watch")],
        [InlineKeyboardButton("⏱ وقت الاشتراك", callback_data="timer_subscribe")],
        [InlineKeyboardButton("🔙 رجوع", callback_data="menu_back")],
    ])


def cancel_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("❌ إلغاء", callback_data="menu_cancel")]
    ])


def guide_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🌐 فتح يوتيوب", url="https://m.youtube.com")],
        [InlineKeyboardButton("🔙 رجوع للقائمة", callback_data="menu_back")],
    ])


async def show_menu(update: Update, text="القائمة الرئيسية:"):
    if update.callback_query:
        await update.callback_query.message.edit_text(text, reply_markup=main_menu_keyboard())
    else:
        await update.message.reply_text(text, reply_markup=main_menu_keyboard())


def ask_link_text(op: str) -> str:
    if op == "subscribe":
        return "أرسل رابط القناة أو @handle أو UC..."
    if op == "like":
        return "أرسل رابط الفيديو أو Video ID (11 حرف) للايك:"
    if op == "watch":
        return "أرسل رابط الفيديو أو Video ID (11 حرف) للمشاهدة:"
    return "أرسل الرابط:"


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if not is_authorized(chat_id):
        return

    user_state[chat_id] = None
    pending.pop(chat_id, None)

    cfg = store.load_config()
    accs = store.load_accounts()
    admins = store.load_admins()

    await update.message.reply_text(
        f"أهلاً 👋\n"
        f"الحسابات: {len(accs)}\n"
        f"الأدمنية: {len(admins)}\n"
        f"البروكسي: {'✅ مفعل' if cfg['proxy_url'] else '❌ غير مفعل'}\n\n"
        f"اختر من الأزرار:",
        reply_markup=main_menu_keyboard(),
    )


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    uid = query.from_user.id
    data = query.data

    if not is_authorized(uid):
        await query.answer("غير مصرح", show_alert=True)
        return

    if data in ("menu_admin", "admin_add", "admin_remove", "admin_list") and not is_owner(uid):
        await query.answer("فقط المالك الأول يقدر يدير الأدمنية", show_alert=True)
        return

    await query.answer()

    if data == "menu_admin":
        user_state[uid] = None
        pending.pop(uid, None)
        await query.message.edit_text("إدارة الأدمن:", reply_markup=admin_keyboard())
        return

    if data == "admin_add":
        user_state[uid] = "wait_admin_add"
        await query.message.edit_text(
            "أرسل آيدي المستخدم اللي تريد تضيفه أدمن:\n"
            "(رقم فقط، مثال: 123456789)",
            reply_markup=cancel_keyboard(),
        )
        return

    if data == "admin_remove":
        user_state[uid] = "wait_admin_remove"
        await query.message.edit_text(
            "أرسل آيدي الأدمن اللي تريد تحذفه:",
            reply_markup=cancel_keyboard(),
        )
        return

    if data == "admin_list":
        admins = store.load_admins()
        if not admins:
            text = "لا توجد أدمنية مضافين حالياً."
        else:
            text = "📋 الأدمنية:\n" + "\n".join(f"- {a}" for a in admins)
        await query.message.edit_text(text, reply_markup=admin_keyboard())
        return

    if data == "menu_accounts":
        user_state[uid] = None
        pending.pop(uid, None)
        await query.message.edit_text(
            "اختر العملية اللي تريد تنفيذها:",
            reply_markup=accounts_keyboard(),
        )
        return

    if data == "menu_timer":
        user_state[uid] = None
        pending.pop(uid, None)
        await query.message.edit_text(
            "اختر نوع المؤقت اللي تريد ضبطه:",
            reply_markup=timer_keyboard(),
        )
        return

    if data in ("op_like", "op_subscribe", "op_watch"):
        op = data.split("_", 1)[1]
        pending[uid] = {"op": op}
        user_state[uid] = "wait_link"
        await query.message.edit_text(
            ask_link_text(op),
            reply_markup=cancel_keyboard(),
        )
        return

    if data in ("timer_like", "timer_watch", "timer_subscribe"):
        op = data.split("_", 1)[1]
        pending[uid] = {"timer_op": op}
        user_state[uid] = "wait_timer_time"
        await query.message.edit_text(
            "أرسل المدة مع الوحدة:\n"
            "`h` ساعة، `m` دقيقة، `s` ثانية، `d` يوم، `mo` شهر\n"
            "مثال: `3h` أو `30m` أو `10s`",
            reply_markup=cancel_keyboard(),
            parse_mode="Markdown",
        )
        return

    if data == "menu_proxy":
        user_state[uid] = "wait_proxy"
        await query.message.edit_text(
            "أرسل رابط البروكسي السكني:\n"
            "`http://user:pass@host:port`\n"
            "أو `socks5://user:pass@host:port`\n\n"
            "(أرسل `مسح` لحذفه)",
            reply_markup=cancel_keyboard(),
            parse_mode="Markdown",
        )
        return

    if data == "menu_cookie":
        user_state[uid] = "wait_cookie"
        await query.message.edit_text(
            "أرسل كوكيز الحساب:\n"
            "1) نص عادي: `SID=...; HSID=...; SAPISID=...`\n"
            "2) ملف `cookies.txt`\n"
            "3) JSON",
            reply_markup=cancel_keyboard(),
            parse_mode="Markdown",
        )
        return

    if data == "menu_guide":
        user_state[uid] = None
        await query.message.edit_text(
            "📱 جيب الكوكيز من تليفونك:\n"
            "1) متصفح يدعم إضافات مثل Edge/Lemur.\n"
            "2) إضافة Cookie-Editor أو Get cookies.txt.\n"
            "3) سجّل دخول يوتيوب.\n"
            "4) صدّر Header String.\n"
            "5) ارسلها للبوت من زر 🍪 إضافة كوكيز حساب.",
            reply_markup=guide_keyboard(),
        )
        return

    if data == "menu_status":
        user_state[uid] = None
        cfg = store.load_config()
        accs = store.load_accounts()
        admins = store.load_admins()

        lines = [f"📊 الحسابات: {len(accs)}"]
        for i, a in enumerate(accs, start=1):
            lines.append(f"- حساب {i}: authuser={a.get('authuser', '0')}")

        lines.append(f"\n👤 الأدمنية: {', '.join(str(x) for x in admins) if admins else 'لا يوجد'}")
        lines.append(f"🌐 البروكسي: {cfg['proxy_url'] if cfg['proxy_url'] else 'غير مفعل'}")

        timers = cfg.get("timers", {})
        for op in ("like", "watch", "subscribe"):
            t = timers.get(op)
            if t:
                lines.append(f"⏱ {op}: {t.get('duration')} ثانية / {t.get('count')} حساب")

        await query.message.edit_text("\n".join(lines), reply_markup=main_menu_keyboard())
        return

    if data == "menu_clear":
        store.clear_accounts()
        await query.message.edit_text("✅ تم مسح كل الحسابات.", reply_markup=main_menu_keyboard())
        return

    if data == "menu_export":
        b64 = store.export_accounts_b64()

        if len(b64) > 3500:
            bio = io.BytesIO(b64.encode("utf-8"))
            bio.name = "accounts_b64.txt"
            await query.message.reply_document(document=bio, caption="نسخة Base64 للحسابات")
            await query.message.edit_text("تم التصدير كملف ✅", reply_markup=main_menu_keyboard())
        else:
            await query.message.edit_text(
                f"`{b64}`\n\nانسخها إلى `ACCOUNTS_COOKIES_B64`",
                reply_markup=main_menu_keyboard(),
                parse_mode="Markdown",
            )
        return

    if data in ("menu_back", "menu_cancel"):
        user_state[uid] = None
        pending.pop(uid, None)
        await query.message.edit_text("القائمة الرئيسية:", reply_markup=main_menu_keyboard())
        return


async def handle_proxy_input(update: Update, text: str):
    cfg = store.load_config()

    if text.strip().lower() in ("مسح", "حذف", "none", "-", "clear"):
        cfg["proxy_url"] = ""
        store.save_config(cfg)
        await update.message.reply_text("✅ تم مسح البروكسي.")
        return

    t = text.strip()
    if not (t.startswith("http://") or t.startswith("https://") or t.startswith("socks5://")):
        await update.message.reply_text("❌ صيغة غير صحيحة. لازم يبدأ بـ http:// أو socks5://")
        return

    cfg["proxy_url"] = t
    store.save_config(cfg)
    await update.message.reply_text("✅ تم حفظ البروكسي السكني.")


async def handle_cookie_input(update: Update, raw_text: str):
    try:
        accounts = cookie_parser.parse_cookies_input(raw_text)
    except Exception as e:
        await update.message.reply_text(f"❌ خطأ بالكوكيز: {e}")
        return

    added, skipped, total = store.add_accounts(accounts)
    await update.message.reply_text(
        f"✅ تمت الإضافة: {added} حساب\n"
        f"⏭ تم تخطي: {skipped}\n"
        f"📊 المجموع: {total} حساب"
    )


async def run_operation(update: Update, op: str, link: str, count: int):
    cfg = store.load_config()
    proxy_url = cfg.get("proxy_url") or None
    accs = store.load_accounts()

    if not accs:
        await update.message.reply_text("❌ لا توجد حسابات. أضف كوكيز أولاً.")
        return

    timer = cfg.get("timers", {}).get(op, {})
    duration = int(timer.get("duration", 0) or 0)
    timer_count = int(timer.get("count", 0) or 0)

    if timer_count > 0:
        count = min(count, timer_count)

    count = min(count, len(accs))

    if count <= 0:
        await update.message.reply_text("❌ العدد غير صحيح.")
        return

    try:
        if op == "subscribe":
            target_id = await asyncio.to_thread(innertube.resolve_channel_id, link)
            target_label = f"Channel ID: {target_id}"
        else:
            target_id = innertube.extract_video_id(link)
            target_label = f"Video ID: {target_id}"
    except Exception as e:
        await update.message.reply_text(f"❌ تعذر تحديد الهدف: {e}")
        return

    await update.message.reply_text(
        f"🎯 {target_label}\n"
        f"⏳ جاري تنفيذ `{op}` على {count} حساب"
        + (f"\n⏱ موزعة على {duration} ثانية" if duration else "")
        + (f"\n🌐 عبر البروكسي" if proxy_url else "\n🌐 بدون بروكسي"),
        parse_mode="Markdown",
    )

    success = 0
    fail = 0
    errors = []

    interval = (duration / count) if duration > 0 and count > 0 else None

    for i, acc in enumerate(accs[:count], start=1):
        if interval:
            delay = interval * random.uniform(0.85, 1.15)
            if i > 1:
                await asyncio.sleep(delay)
        else:
            await asyncio.sleep(random.uniform(1.0, 3.0))

        try:
            if op == "subscribe":
                res = await asyncio.to_thread(innertube.subscribe_account, acc, target_id, proxy_url)
            elif op == "like":
                res = await asyncio.to_thread(innertube.like_video, acc, target_id, proxy_url)
            else:
                res = await asyncio.to_thread(innertube.watch_video, acc, target_id, proxy_url, 10)

            ok, status, preview = res

            if ok:
                success += 1
            else:
                fail += 1
                errors.append(f"حساب {i}: HTTP {status} - {preview[:80]}")

        except Exception as e:
            fail += 1
            errors.append(f"حساب {i}: {e}")

    summary = (
        f"✅ نجح: {success}\n"
        f"❌ فشل: {fail}\n"
        f"📊 المجموع: {count}"
    )
    if duration:
        summary += f"\n⏱ المدة: {duration} ثانية"

    if errors:
        summary += "\n\nأول الأخطاء:\n" + "\n".join(errors[:10])

    await update.message.reply_text(summary)


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if not is_authorized(chat_id):
        return

    state = user_state.get(chat_id)
    text = update.message.text or ""

    if text.startswith("/subscribe"):
        parts = text.split(maxsplit=1)
        if len(parts) < 2:
            await update.message.reply_text("الاستخدام: /subscribe UC... أو @handle")
            return
        count = len(store.load_accounts()) or 1
        await run_operation(update, "subscribe", parts[1].strip(), count)
        return

    if text.startswith("/menu") or text.startswith("/start"):
        await start_cmd(update, context)
        return

    # فتح إدارة الأدمن بالعربي
    if text.strip() in ("أدمن", "ادمن", "admin", "Admin"):
        if not is_owner(chat_id):
            await update.message.reply_text("❌ فقط المالك الأول يقدر يدير الأدمنية.")
            return
        user_state[chat_id] = None
        pending.pop(chat_id, None)
        await update.message.reply_text("إدارة الأدمن:", reply_markup=admin_keyboard())
        return

    if state == "wait_admin_add":
        try:
            admin_id = parse_int(text)
        except Exception:
            await update.message.reply_text("❌ أرسل رقم آيدي صحيح، مثال: 123456789")
            return

        if admin_id == OWNER_ID:
            await update.message.reply_text("هذا المالك الأول أصلاً.")
            return

        ok = store.add_admin(admin_id)
        user_state[chat_id] = None

        if ok:
            await update.message.reply_text(f"✅ تم إضافة الأدمن: {admin_id}")
        else:
            await update.message.reply_text("هذا المستخدم أدمن مسبقاً.")
        await show_menu(update)
        return

    if state == "wait_admin_remove":
        try:
            admin_id = parse_int(text)
        except Exception:
            await update.message.reply_text("❌ أرسل رقم آيدي صحيح.")
            return

        ok = store.remove_admin(admin_id)
        user_state[chat_id] = None

        if ok:
            await update.message.reply_text(f"✅ تم حذف الأدمن: {admin_id}")
        else:
            await update.message.reply_text("هذا المستخدم مو ضمن الأدمنية.")
        await show_menu(update)
        return

    if state == "wait_proxy":
        user_state[chat_id] = None
        await handle_proxy_input(update, text)
        await show_menu(update)
        return

    if state == "wait_cookie":
        user_state[chat_id] = None
        await handle_cookie_input(update, text)
        await show_menu(update)
        return

    if state == "wait_link":
        op = pending.get(chat_id, {}).get("op")
        if not op:
            user_state[chat_id] = None
            await show_menu(update)
            return

        pending[chat_id]["link"] = text.strip()
        user_state[chat_id] = "wait_count"
        await update.message.reply_text(
            "أرسل العدد (عدد الحسابات اللي تريد تنفذ عليها العملية):"
        )
        return

    if state == "wait_count":
        try:
            count = parse_int(text)
        except Exception:
            await update.message.reply_text("❌ أرسل رقم صحيح، مثال: 10")
            return

        op = pending.get(chat_id, {}).get("op")
        link = pending.get(chat_id, {}).get("link")

        user_state[chat_id] = None
        pending.pop(chat_id, None)

        await run_operation(update, op, link, count)
        await show_menu(update)
        return

    if state == "wait_timer_time":
        try:
            duration = parse_duration(text)
        except Exception:
            await update.message.reply_text(
                "❌ صيغة غير صحيحة. مثال: `3h` أو `30m` أو `10s`",
                parse_mode="Markdown",
            )
            return

        pending[chat_id]["timer_duration"] = duration
        user_state[chat_id] = "wait_timer_count"
        await update.message.reply_text(
            f"✅ المدة: {duration} ثانية\n"
            "أرسل العدد (عدد الحسابات اللي تكمل خلال هذه المدة):"
        )
        return

    if state == "wait_timer_count":
        try:
            count = parse_int(text)
        except Exception:
            await update.message.reply_text("❌ أرسل رقم صحيح، مثال: 100")
            return

        op = pending.get(chat_id, {}).get("timer_op")
        duration = pending.get(chat_id, {}).get("timer_duration")

        cfg = store.load_config()
        cfg.setdefault("timers", {})[op] = {
            "duration": duration,
            "count": count,
        }
        store.save_config(cfg)

        user_state[chat_id] = None
        pending.pop(chat_id, None)

        await update.message.reply_text(
            f"✅ تم حفظ مؤقت `{op}`: {duration} ثانية / {count} حساب",
            parse_mode="Markdown",
        )
        await show_menu(update)
        return

    await update.message.reply_text("استخدم /menu لعرض الأزرار.")


async def on_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if not is_authorized(chat_id):
        return

    state = user_state.get(chat_id)
    doc = update.message.document

    if state != "wait_cookie":
        await update.message.reply_text("اضغط زر 🍪 إضافة كوكيز حساب أولاً.")
        return

    try:
        file = await doc.get_file()
        content = await file.download_as_bytearray()
        raw_text = content.decode("utf-8", errors="ignore")
    except Exception as e:
        await update.message.reply_text(f"❌ تعذر قراءة الملف: {e}")
        return

    user_state[chat_id] = None
    await handle_cookie_input(update, raw_text)
    await show_menu(update)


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
