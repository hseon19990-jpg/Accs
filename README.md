# YouTube Auto Subscribe Bot

بوت تيليجرام يشترك بحسابك على يوتيوب في قناة معيّنة عبر أمر واحد.

## الإعداد المحلي (مرة واحدة)

1. Google Cloud Console:
   - أنشئ مشروع
   - فعّل YouTube Data API v3
   - OAuth consent screen (أو Google Auth Platform → Audience): اضغط Publish app حتى تصير الحالة In production (بوضع Testing التوكن ينتهي بعد 7 أيام)
   - Credentials → OAuth 2.0 Client ID → Desktop app
   - حمّل `client_secret.json` وحطه جنب `auth.py`

2. Telegram:
   - من @BotFather: /newbot → خذ التوكن
   - من @userinfobot: خذ آيديك

3. تثبيت:
   pip install -r requirements.txt

4. توليد التوكن:
   python auth.py
   يفتح المتصفح، وافق بحسابك، ويطبع لك GOOGLE_TOKEN_B64 (هذا سر، لا تشاركه).

## النشر على Railway

1. ارفع الملفات على GitHub
2. Railway → New Project → Deploy from GitHub
3. Variables:
   - TELEGRAM_BOT_TOKEN
   - OWNER_CHAT_ID
   - GOOGLE_TOKEN_B64
4. أمر التشغيل محدد في railway.json

## الاستخدام

/subscribe UCxxxxxxxxxxxxxxxxxxxxxx
