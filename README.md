# YouTube InnerTube Bot

## المتغيرات في Railway
- TELEGRAM_BOT_TOKEN (إجباري) - التوكن الجديد من BotFather
- OWNER_CHAT_ID (إجباري) - آيديك
- PROXY_URL (اختياري)
- DATA_DIR (اختياري، للـ Volume)

## ملاحظات مهمة
- Replicas = 1 دائماً (وإلا يطلع Conflict)
- بعد تغيير التوكن: احذف الملفات القديمة من GitHub وارفع الجديدة، ثم Redeploy
- لا تستخدم parse_mode بالرسائل (كان يسبب BadRequest)

## الأزرار
- 👥 الحسابات (لايك/اشتراك/مشاهدة)
- ⏱ المؤقت والفرق
- 👤 إدارة الأدمن
- 🌐 البروكسي
- 🍪 إضافة كوكيز
- 📊 الحالة
- 🧹 مسح الحسابات
- 📤 تصدير Base64
