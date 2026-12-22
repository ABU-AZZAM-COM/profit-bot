# خطة إصلاح/ضبط Render — الحالة الحالية

## القرارات المعتمدة
- اللوحة تُنشر على Render داخل نفس خدمة `profit-bot` ومحمية بمصادقة `ADMIN_TOKEN`.
- جلسة Pyrogram تعمل على Render فقط؛ أُوقف `bot_adapter.py` المحلي (PID 4204) ولا يُشغَّل `pyrogram_client.py` محلياً.

## ما تم تنفيذه
- `render_service.py`: دمج `dashboard.app` تحت المسار `/` بعد `/ping` و`/health`، مع إبقاء نقاط الفحص أولاً.
- `dashboard.py`: إضافة مصادقة عبر `ADMIN_TOKEN` (رأس `X-Admin-Token` أو كوكي بعد `/login`)، وحماية `/` و`/api/*` و`/media`، وتعطيل `/docs`.
- `render.yaml`: `healthCheckPath: /ping` وإضافة `ADMIN_TOKEN` ضمن متغيرات البيئة.
- مراقب العمال: تسجيل سجل مختصر عند سقوط أي عامل مع تأخير متصاعد حقيقي (2–30 ثانية) بدلاً من إعادة الضبط الفوري.
- الاختبارات: `python -m pytest -q` ناجحة.

## ما يتبقى على المستخدم
1. إبطال/تدوير مفتاح Render API الذي ظهر سابقاً في المحادثة.
2. ضبط `ADMIN_TOKEN` في Render Environment (رمز عشوائي طويل) — بدونه يعمل البوت لكن اللوحة ترفض الطلبات الخارجية.
3. مراقبة `/health` بعد النشر؛ سجلات `[render:bot_adapter]` و`[render:pyrogram_client]` ستكشف سبب سقوط العامل المتكرر.
4. التحقق من استقرار الخدمة بعد النشر عبر `/ping` و`/health`.
