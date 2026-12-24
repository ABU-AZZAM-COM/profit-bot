"""كل النصوص التي يراها المستخدم — العربية والإنجليزية.

مفاتيح اللغتين مطابقة تماماً (يتحقق من ذلك اختبار) لتفادي رسائل ناقصة.
"""

from typing import Any

AR = "ar"
EN = "en"

T: dict[str, dict[str, str]] = {
    AR: {
        # -- شاشات التسجيل -------------------------------------------------
        "start_title": "أهلاً بك يا بطل 👋",
        "start_body": (
            "انضم إلى ملايين الأشخاص حول العالم الذين يساهمون في تطوير "
            "نماذج الذكاء الاصطناعي.\n\n"
            "كل صورة ترسلها تُدرّب الذكاء الاصطناعي على التعرّف على الصور بدقّة أعلى، "
            "وتساعده على تطوير خبرته.\n\n"
            "💰 تكسب مالاً مقابل كل صورة ترسلها وتُعتمد.\n"
            "🗑️ خلال يومين تُحذف صورك تلقائياً من أنظمة الذكاء الاصطناعي."
        ),
        "start_consent": (
            "بالضغط على «موافق وابدأ» توافق على استخدام صورك في تحسين نماذج "
            "الذكاء الاصطناعي، وتبدأ بجمع رصيدك."
        ),
        "start_cta": "موافق وابدأ",
        "access_title": "كود الدخول",
        "access_body": (
            "هذا البوت يعمل برمز دخول خاص.\n"
            "أرسل الرمز الذي حصلت عليه (مثال: #SF5124) للمتابعة."
        ),
        "access_invalid": "❌ الرمز غير صحيح أو منتهي الصلاحية.\nتأكد من الرمز وأرسله مرة أخرى.",
        "access_exhausted": "❌ انتهى عدد مرات استخدام هذا الرمز.",
        "access_disabled": "❌ هذا الرمز معطَّل حالياً. تواصل مع المالك.",
        "access_unknown": "❌ لا يوجد رمز بهذا الشكل.",
        "access_attempts": "تبقّى لك {left} محاولات.",
        "access_locked": "تجاوزت عدد المحاولات. تواصل مع المالك للحصول على رمز جديد.",
        "access_welcome": "أهلاً بك! تم التحقق من رمزك ✓",
        "lang_title": "اختر لغتك",
        "lang_ar": "العربية",
        "lang_en": "English",
        "step": "الخطوة {n}/{total} — {name}",
        "step_language": "اللغة",
        "step_wallet": "المحفظة",
        "step_address": "عنوان المحفظة",
        "step_terms": "الشروط",
        "wallet_title": "اختر المحفظة التي ستستلم عليها أرباحك",
        "wallet_paypal": "PayPal",
        "wallet_shamcash": "شام كاش",
        "wallet_google": "محفظة جوجل",
        "address_title": "عنوان محفظتك",
        "address_body": (
            "أرسل عنوان المحفظة الذي تريد استلام الأرباح عليه.\n"
            "البريد الإلكتروني أو رقم الحساب، حسب نوع المحفظة."
        ),
        "address_hint": "اكتب العنوان هنا…",
        "address_prompt_paypal": "أرسل بريد PayPal الذي تريد استلام الأرباح عليه (name@example.com).",
        "address_prompt_shamcash": "أرسل كود حساب شام كاش (32 حرفاً) الذي تريد استلام الأرباح عليه — انسخه كاملاً من التطبيق (النص الذي يظهر أسفل رمز QR).",
        "address_prompt_google": "أرسل بريد حساب Google الذي تريد استلام الأرباح عليه.",
        "address_invalid": "❌ {reason}\nأرسل الحساب مرة أخرى بالطريقة الصحيحة.",
        "address_reason_empty": "لم تصلني أي بيانات.",
        "address_reason_paypal_email": "أرسل بريداً إلكترونياً صحيحاً مثل name@example.com.",
        "address_reason_google_email": "أرسل بريد حساب Google الصحيح مثل name@gmail.com.",
        "address_reason_shamcash_format": "كود حساب شام كاش غير صحيح: يجب أن يكون 32 حرفاً (أرقام وحروف a-f). انسخه كاملاً من التطبيق.",        "terms_title": "شروط الاشتراك",
        "terms_body": (
            "• لا تُقبل الصور المعمولة بالذكاء الاصطناعي.\n"
            "• لا تُقبل الصور ذات الجودة المنخفضة.\n"
            "• لا تُقبل الصور الفارغة.\n"
            "• تُستخدم صورك لتحسين نماذج الذكاء الاصطناعي، وتُحذف تلقائياً خلال يومين.\n"
            "• أرسل 3 صور على الأقل كل يوم؛ من لم يفعل ذلك يخصم منه 35% من أرباح صوره في ذلك اليوم.\n"
            "• أي صورة أو وصف يُرسَل خارج القسم المخصص له يخصم منه 20$ من رصيده.\n"
            "• يُفحص الجودة آلياً ثم تراجع الإدارة الصورة قبل احتساب نقاطها، وقد تُرفض؛ يمكنك طلب «إعادة المراجعة».\n"
            "• نرسل لك صورة لتكتب لها وصفاً فقط.\n"
            "• السحب متاح عند 5$ تقريباً.\n\n"
            "بالضغط على «موافق» أنت توافق على هذه الشروط."
        ),
        "agree": "موافق",
        "restart": "ابدأ من جديد",
        "cancelled": "تم الإلغاء. يمكنك البدء من جديد متى شئت.",
        # -- القائمة الرئيسية ------------------------------------------------
        "menu_title": "حسابك جاهز ✅",
        "menu_body": "اختر ما تريد من الأزرار بالأسفل.",
        "btn_upload": "إرسال صورة",
        "btn_caption": "وصف صورة",
        "btn_account": "حسابي",
        "btn_balance": "رصيدي",
        "btn_withdraw": "سحب",
        "btn_menu": "القائمة",
        "btn_back": "رجوع",
        "btn_cancel": "إلغاء",
        "btn_share": "مشاركة رابط الدعوة",
        "btn_change_wallet": "تغيير المحفظة",
        "btn_recheck": "إعادة المراجعة",
        "btn_help": "مساعدة",
        "keyboard_placeholder": "اختر من الأزرار السريعة…",
        "keyboard_ready": (
            "⌨️ الأزرار السريعة أسفل المحادثة: اضغط أي زر لفتحه مباشرة — "
            "وكل ضغطة تنظّف ما قبلها وتعرض شاشة واحدة."
        ),
        "help_title": "كيف تستخدم البوت",
        "help_body": (
            "1) من «إرسال صورة» أرسل صورة، وبعد الفحص والمراجعة تُضاف نقاطها إلى رصيدك.\n"
            "2) من «وصف صورة» سنرسل لك صورة من مخزوننا لتكتب لها وصفاً.\n"
            "3) «رصيدي» يعرض رصيدك ومهامك وإحالاتك.\n"
            "4) «سحب» لطلب سحب الرصيد (500 سنت = 5$).\n"
            "5) «حسابي» لمتابعة مهامك وسجل سحبك وتغيير محفظتك.\n\n"
            "الأوامر: /menu /balance /account /withdraw /cancel"
        ),
        "wallet_change_title": "تغيير المحفظة",
        "wallet_change_body": "اختر محفظتك الجديدة، ثم أرسل عنوانها في الرسالة التالية.",
        "wallet_changed": "تم تحديث محفظتك بنجاح.",
        "task_reopened_note": "أُعيد فتح المهمة {id} وهي الآن قيد المراجعة.",
        "account_qr_caption": "كود حسابك في {wallet}:\n<code>{code}</code>\nاحتفظ به للاستخدام.",
        "account_send_text": (
            "أرسل الكود **نصياً** هنا: انسخ الـ32 خانة التي تظهر أسفل رمز QR "
            "في تطبيق شام كاش (أو انسخها من زر «نسخ»)، ولا ترسل صورة."
        ),
        "account_qr_failed": "تعذّر قراءة الكود. أرسل الكود نصياً (32 خانة).",
        # -- شاشات فرعية ------------------------------------------------------
        "upload_title": "إرسال صورة",
        "upload_body": "أرسل الصورة الآن إلى بوت تليجرام، وبعد فحص الجودة ومراجعة الإدارة تُحتسب نقاطها.",
        "caption_title": "وصف صورة",
        "caption_body": "اكتب وصفاً واضحاً للصورة المرسلة لك، وسيُضاف الوصف كمهمة.",
        "balance_title": "رصيدك",
        "balance_body": (
            "الرصيد: {balance}$  ({points} نقطة)\n"
            "المعادلة: {per_dollar} نقطة = 1$\n"
            "الحد الأدنى للسحب: {minimum}$\n"
            "مقبولة: {a} | مرفوضة: {r} | قيد المراجعة: {p}\n"
            "الإحالات: {ref}/{need}\n"
            "محفظتك: {wallet}"
        ),
        "account_title": "حسابي",
        "account_body": (
            "الرصيد: {balance}$  ({points} نقطة)\n"
            "محفظتك: {wallet}\n"
            "عنوان المحفظة: <code>{address}</code>\n"
            "المعادلة: {per_dollar} نقطة = 1$ | الحد الأدنى للسحب: {minimum}$\n"
            "{summary}\n\n"
            "{tasks}\n\n"
            "{withdrawals}\n\n"
            "{daily}"
        ),
        "daily_usage_title": "استهلاكك اليوم:",
        "daily_usage_none": "لم ترسل أي صورة اليوم.",
        "category_title": "اختر نوع الصورة",
        "gender_title": "من هو الشخص في الصورة؟",
        "gender_body": (
            "نسأل أولاً لأن بعض الأقسام تخصّ الشخص ونقاطها تختلف حسب النوع.\n"
            "اختر ثم نتابع."
        ),
        "btn_male": "رجل",
        "btn_female": "أنثى",
        "theme_body": (
            "اختر المجموعة التي تناسب صورتك — كل مجموعة تجمع أنواعاً متقاربة "
            "وكل نوع منها بنقاط مختلفة."
        ),
        "verify_ok": "✅ اجتازت الصورة فحص الجودة\n{points} — تُضاف إلى رصيدك بعد قبول المراجعة ({money}$).",
        "verify_pending": "🔎 تم فحص جودة الصورة ({score}/100{note}) وهي قيد مراجعة الإدارة لتأكيد النقاط.",
        "verify_duplicate": "🔎 أظهر الفحص أن الصورة مكرّرة — ستراجعها الإدارة لتأكيد الاستحقاق.",
        "category_body": (
            "لكل نوع نقاط مختلفة — كل {per_dollar} نقطة تساوي 1$، "
            "والنقاط تعتمد على دقة الصورة وجودتها."
        ),
        "category_points_range": "{min}–{max} نقطة",
        "category_points_single": "{points} نقطة",
        "category_limit_reached": "بلغت الحد اليومي لهذا النوع ({limit} صورة). جرّب نوعاً آخر أو انتظر الغد.",
        "category_unavailable": "عذراً، هذا النوع غير متوفر حالياً. اختر نوعاً آخر من القائمة.",
        "category_already_sent": "تم الإرسال من هذا النوع مسبقاً، حاول في وقت آخر.",
        "category_locked": "🔒 مُرسَل اليوم",
        "upload_after_pick": "أرسل صورة واحدة من هذا النوع: {label}",
        "upload_warning": (
            "⚠️ لن تُحتسب أي صورة ليست ضمن القسم المخصص لها، "
            "ولا صورة بلا وصف."
        ),
        "describe_title": "اكتب وصفاً قصيراً",
        "describe_body": (
            "اكتب وصفاً قصيراً (من 3 إلى 20 كلمة) يوضّح محتوى الصورة، "
            "فسيساعد ذلك في اعتماد الصورة واحتساب نقاطها."
        ),
        "describe_hint": "اكتب وصفك هنا…",
        "describe_too_short": "الوصف قصير جداً — اكتب 3 كلمات على الأقل.",
        "account_summary": "مقبولة: {a} | مرفوضة: {r} | قيد المراجعة: {p}",
        "account_tasks": "المهام:",
        "account_withdrawals": "سجل السحب:",
        "account_no_tasks": "لا توجد مهام بعد.",
        "account_no_withdrawals": "لا توجد طلبات سحب.",
        "status_pending": "قيد المراجعة",
        "status_accepted": "مقبولة",
        "status_rejected": "مرفوضة",
        "wd_requested": "مطلوب",
        "wd_paid": "مدفوع",
        "wd_rejected": "مرفوض",
        "withdraw_title": "طلب سحب",
        "withdraw_body": (
            "الرصيد المتاح: {balance}$\n"
            "الحد الأدنى للسحب: {minimum}$\n"
            "أرسل المبلغ بالسنتات (مثال: 500 يعني 5$)."
        ),
        # -- ردود النظام -------------------------------------------------------
        "welcome": "أهلاً بك! لنبدأ التسجيل خطوة بخطوة.",
        "submitted": "تم إرسال المهمة للمراجعة.",
        "submitted_points": "📤 تم إرسال الصورة — {points} متوقعة ({money}$). ستُضاف لرصيدك بعد المراجعة.",
        "photo_received": (
            "🔎 صورتك اجتازت الاستلام، وتخضع لفحص الجودة ثم مراجعة الإدارة.\n"
            "ستُضاف النقاط إلى رصيدك فور قبولها، وتصلك رسالة بالنتيجة.\n"
            "شكراً لانتظارك."
        ),
        "daily_penalty_notice": (
            "⚠️ خُصمت {points} نقطة لأن عدد صورك في ذلك اليوم كان {images} صور فقط "
            "(الحد الأدنى {min} صور يومياً)."
        ),
        "category_pick_first": "اختر نوع الصورة أولاً 👇",
        "accepted": "تم قبول المهمة وأضفنا {amount}$ لرصيدك.",
        "accepted_points": "✅ تم قبول الصورة — {points} نقطة ({amount}$) أُضيفت إلى رصيدك.",
        "accepted_points_penalty": (
            "✅ تم قبول الصورة — {points} نقطة ({amount}$) أُضيفت إلى رصيدك.\n"
            "⚠️ خُصمت {penalty} نقطة لأن عدد صورك اليوم أقل من {min} صور."
        ),
        "rejected_penalty": (
            "❌ تم رفض الصورة: {reason}\n"
            "خُصم {penalty}$ لأن الإرسال كان خارج القسم المخصص."
        ),
        "rejected": "تم رفض المهمة. يمكنك طلب «إعادة المراجعة» من «حسابي».",
        "rejected_reason": "تم رفض المهمة: {reason}. يمكنك طلب «إعادة المراجعة» من «حسابي».",
        "reopened": "أُعيدت المهمة للمراجعة.",
        "balance_changed": (
            "💰 تم تحديث رصيدك: {change}\n"
            "الرصيد الحالي: {balance}$\n"
            "السبب: {reason}"
        ),
        "no_reason": "تعديل من الإدارة",
        "referral_share_message": (
            "🎁 رابط الدعوة الخاص بك:\n{link}\n\n"
            "شارك الرابط مع أصدقائك؛ عند انضمامهم وإكمال التسجيل تحصل على {reward}$ لكل إحالة ناجحة."
        ),
        "referral_reward_notice": "🎉 انضم شخص عبر رابط الإحالة الخاص بك! أُضيف {amount}$ إلى رصيدك.",
        "gift_added": "🎁 مبروك! حصلت على هدية بقيمة {amount}$ من الإدارة.\nرصيدك الحالي: {balance}$.",
        "withdraw_paid": "✅ تم دفع طلب السحب #{id} بمبلغ {amount}$ إلى محفظتك.",
        "withdraw_rejected": (
            "↩️ تم رفض طلب السحب #{id} وأُعيد مبلغ {amount}$ إلى رصيدك.\n"
            "رصيدك الحالي: {balance}$."
        ),
        "withdraw_done": "تم تسجيل طلب السحب.",
        "min_withdraw": "الحد الأدنى للسحب {amount}$.",
        "no_balance": "رصيدك غير كافٍ.",
        "no_wallet": "أكمل التسجيل واختر محفظة أولاً.",
        "no_stock": "لا توجد صور في المخزون بعد.",
        "banned": "حسابك موقوف.",
        "need_access": "يلزم تفعيل حسابك بكود دخول صالح قبل استخدام البوت. أرسل /start للبدء.",
        "cancel": "أُلغي.",
        "stored": "حُفظت رسالتك في صندوق الوارد.",
        "invalid_number": "أدخل رقماً صحيحاً بالسنتات.",
        "share_prompt": "شارك رابط الدعوة مع أصدقائك لكسب مكافأة.",
    },
    EN: {
        # -- Registration screens --------------------------------------------
        "start_title": "Welcome aboard, hero 👋",
        "start_body": (
            "Join millions of people worldwide helping to build better AI models.\n\n"
            "Every image you send trains AI to recognise images with greater accuracy "
            "and helps it get smarter.\n\n"
            "💰 You earn money for every image you send that gets approved.\n"
            "🗑️ Within two days your images are automatically deleted from the AI systems."
        ),
        "start_consent": (
            "Press 'Agree & start' to consent to using your images to improve AI models "
            "and start earning now."
        ),
        "start_cta": "Agree & start",
        "access_title": "Access code",
        "access_body": (
            "This bot works with a private access code.\n"
            "Send the code you received (e.g. #SF5124) to continue."
        ),
        "access_invalid": "❌ That code is not valid or has expired.\nCheck it and send it again.",
        "access_exhausted": "❌ This code has no uses left.",
        "access_disabled": "❌ This code is disabled right now. Please contact the owner.",
        "access_unknown": "❌ No code with that format exists.",
        "access_attempts": "You have {left} attempts left.",
        "access_locked": "Too many attempts. Contact the owner for a new code.",
        "access_welcome": "Welcome! Your code was verified ✓",
        "lang_title": "Choose your language",
        "lang_ar": "العربية",
        "lang_en": "English",
        "step": "Step {n}/{total} — {name}",
        "step_language": "Language",
        "step_wallet": "Wallet",
        "step_address": "Wallet address",
        "step_terms": "Terms",
        "wallet_title": "Choose the wallet you want to receive your earnings on",
        "wallet_paypal": "PayPal",
        "wallet_shamcash": "Sham Cash",
        "wallet_google": "Google Wallet",
        "address_title": "Your wallet address",
        "address_body": (
            "Send the wallet address you want to receive your earnings on.\n"
            "An email address or an account number, depending on the wallet."
        ),
        "address_hint": "Type the address here…",
        "address_prompt_paypal": "Send the PayPal email you want to receive your earnings on (name@example.com).",
        "address_prompt_shamcash": "Send your Sham Cash account code (32 characters) that you want to receive the earnings on — copy it in full from the app or below the QR code.",
        "address_prompt_google": "Send the Google account email you want to receive your earnings on.",
        "address_invalid": "❌ {reason}\nPlease send the account again in the correct format.",
        "address_reason_empty": "I did not receive any details.",
        "address_reason_paypal_email": "Send a valid email address such as name@example.com.",
        "address_reason_google_email": "Send a valid Google account email such as name@gmail.com.",
        "address_reason_shamcash_format": "That Sham Cash code is not valid: it must be 32 characters (digits and a-f letters). Copy it in full from the app.",
        "terms_title": "Subscription terms",
        "terms_body": (
            "• AI-generated images are not accepted.\n"
            "• Low-quality images are not accepted.\n"
            "• Empty images are not accepted.\n"
            "• Your images are used to improve AI models and are deleted automatically within two days.\n"
            "• Send at least 3 photos every day; otherwise 35% of that day's earnings is deducted.\n"
            "• Sending a photo or description outside its category costs you $20 from your balance.\n"
            "• Images pass an automated quality check and are then reviewed by the admin; "
            "you can request a 'Recheck'.\n"
            "• We send you an image and you only write a description.\n"
            "• Withdrawal is available around $5.\n\n"
            "Press 'Agree' to accept these terms."
        ),
        "agree": "Agree",
        "restart": "Start over",
        "cancelled": "Cancelled. You can start again whenever you like.",
        # -- Main menu --------------------------------------------------------
        "menu_title": "Your account is ready ✅",
        "menu_body": "Pick what you want from the buttons below.",
        "btn_upload": "Upload photo",
        "btn_caption": "Describe photo",
        "btn_account": "My account",
        "btn_balance": "Balance",
        "btn_withdraw": "Withdraw",
        "btn_menu": "Menu",
        "btn_back": "Back",
        "btn_cancel": "Cancel",
        "btn_share": "Share referral link",
        "btn_change_wallet": "Change wallet",
        "btn_recheck": "Recheck",
        "btn_help": "Help",
        "keyboard_placeholder": "Pick from the quick buttons…",
        "keyboard_ready": (
            "⌨️ Quick buttons below the chat: tap any one to open it — "
            "each tap clears the previous messages and shows one screen."
        ),
        "help_title": "How to use the bot",
        "help_body": (
            "1) 'Upload photo' sends a photo; after the quality check and admin review, its points are added.\n"
            "2) 'Describe photo' sends you a stock photo to write a description for.\n"
            "3) 'Balance' shows your balance, tasks and referrals.\n"
            "4) 'Withdraw' requests a payout (500 cents = $5).\n"
            "5) 'My account' tracks your tasks, withdrawal history and wallet.\n\n"
            "Commands: /menu /balance /account /withdraw /cancel"
        ),
        "wallet_change_title": "Change wallet",
        "wallet_change_body": "Pick your new wallet, then send its address in the next message.",
        "wallet_changed": "Your wallet was updated.",
        "task_reopened_note": "Task {id} was reopened and is pending review again.",
        "account_qr_caption": "Your {wallet} account code:\n<code>{code}</code>\nKeep it for your records.",
        "account_send_text": (
            "Send the code **as text** here: copy the 32 characters shown under the QR code "
            "in the Sham Cash app (or use the copy button) — do not send a photo."
        ),
        "account_qr_failed": "I could not read the code. Send it as text (32 characters).",
        # -- Sub screens -------------------------------------------------------
        "upload_title": "Upload a photo",
        "upload_body": "Send the photo to the Telegram bot now; after the quality check and admin review, you earn points.",
        "caption_title": "Describe a photo",
        "caption_body": "Write a clear description for the photo you were sent; it becomes a task.",
        "balance_title": "Your balance",
        "balance_body": (
            "Balance: {balance}$  ({points} points)\n"
            "Rate: {per_dollar} points = $1\n"
            "Minimum withdrawal: {minimum}$\n"
            "Accepted: {a} | Rejected: {r} | Pending: {p}\n"
            "Referrals: {ref}/{need}\n"
            "Wallet: {wallet}"
        ),
        "account_title": "My account",
        "account_body": (
            "Balance: {balance}$  ({points} points)\n"
            "Wallet: {wallet}\n"
            "Wallet address: <code>{address}</code>\n"
            "Rate: {per_dollar} points = $1 | Minimum withdrawal: {minimum}$\n"
            "{summary}\n\n"
            "{tasks}\n\n"
            "{withdrawals}\n\n"
            "{daily}"
        ),
        "daily_usage_title": "Your usage today:",
        "daily_usage_none": "No photos sent today.",
        "category_title": "Choose the photo type",
        "gender_title": "Who is the person in the photo?",
        "gender_body": (
            "We ask first because some sections are person-specific and carry different points.\n"
            "Pick one to continue."
        ),
        "btn_male": "Male",
        "btn_female": "Female",
        "theme_body": (
            "Pick the group that matches your photo — each group holds related "
            "types with their own points."
        ),
        "verify_ok": "✅ Your image passed the quality check\n{points} — added after admin approval ({money}$).",
        "verify_pending": "🔎 Quality checked ({score}/100{note}); awaiting admin review to confirm points.",
        "verify_duplicate": "🔎 A duplicate image was flagged — the admin will review its eligibility.",
        "category_body": (
            "Each type has its own points — every {per_dollar} points is $1, "
            "and the points depend on the photo resolution and quality."
        ),
        "category_points_range": "{min}–{max} points",
        "category_points_single": "{points} points",
        "category_limit_reached": "You reached the daily limit for this type ({limit} photos). Try another type or come back tomorrow.",
        "category_unavailable": "Sorry, this type is currently unavailable. Please choose another type from the menu.",
        "category_already_sent": "You already sent this type — please try again later.",
        "category_locked": "🔒 sent today",
        "upload_after_pick": "Send one photo of this type: {label}",
        "upload_warning": (
            "⚠️ Photos that do not match the chosen category, or that have no "
            "description, will not be counted."
        ),
        "describe_title": "Add a short description",
        "describe_body": (
            "Write a short description (3 to 20 words) of what the photo shows — "
            "it helps the photo be approved and earn its points."
        ),
        "describe_hint": "Type your description here…",
        "describe_too_short": "The description is too short — write at least 3 words.",
        "account_summary": "Accepted: {a} | Rejected: {r} | Pending: {p}",
        "account_tasks": "Tasks:",
        "account_withdrawals": "Withdrawal history:",
        "account_no_tasks": "No tasks yet.",
        "account_no_withdrawals": "No withdrawal requests.",
        "status_pending": "pending",
        "status_accepted": "accepted",
        "status_rejected": "rejected",
        "wd_requested": "requested",
        "wd_paid": "paid",
        "wd_rejected": "rejected",
        "withdraw_title": "Withdrawal request",
        "withdraw_body": (
            "Available balance: {balance}$\n"
            "Minimum withdrawal: {minimum}$\n"
            "Send the amount in cents (e.g. 500 means $5)."
        ),
        # -- System replies ----------------------------------------------------
        "welcome": "Welcome! Let's register step by step.",
        "submitted": "Task submitted for review.",
        "submitted_points": "📤 Your photo was sent — {points} expected ({money}$). It will be added to your balance after the review.",
        "photo_received": (
            "🔎 Your photo was received and goes through a quality check followed by admin review.\n"
            "Points are added as soon as it is approved, and you will be notified.\n"
            "Thank you for your patience."
        ),
        "daily_penalty_notice": (
            "⚠️ {points} points were deducted because you sent only {images} photos that day "
            "(the minimum is {min} photos per day)."
        ),
        "category_pick_first": "Choose the photo type first 👇",
        "accepted": "Task accepted, {amount}$ added to your balance.",
        "accepted_points": "✅ Your photo was accepted — {points} points ({amount}$) added to your balance.",
        "accepted_points_penalty": (
            "✅ Your photo was accepted — {points} points ({amount}$) added to your balance.\n"
            "⚠️ {penalty} points were deducted because you sent fewer than {min} photos today."
        ),
        "rejected_penalty": (
            "❌ Your photo was rejected: {reason}\n"
            "${penalty} was deducted because it was sent outside its category."
        ),
        "rejected": "Task rejected. You can request a 'Recheck' from My account.",
        "rejected_reason": "Task rejected: {reason}. You can request a 'Recheck' from My account.",
        "reopened": "Task reopened for review.",
        "balance_changed": (
            "💰 Your balance was updated: {change}\n"
            "Current balance: {balance}$\n"
            "Reason: {reason}"
        ),
        "no_reason": "Admin adjustment",
        "referral_share_message": (
            "🎁 Your referral link:\n{link}\n\n"
            "Share it with friends; when they join and complete registration you earn {reward}$ for each successful referral."
        ),
        "referral_reward_notice": "🎉 Someone joined through your referral link! {amount}$ was added to your balance.",
        "gift_added": "🎁 Congratulations! You received a gift of {amount}$ from the admin.\nCurrent balance: {balance}$.",
        "withdraw_paid": "✅ Withdrawal #{id} of {amount}$ was paid to your wallet.",
        "withdraw_rejected": (
            "↩️ Withdrawal #{id} was rejected and {amount}$ was returned to your balance.\n"
            "Current balance: {balance}$."
        ),
        "withdraw_done": "Withdrawal request recorded.",
        "min_withdraw": "Minimum withdrawal is {amount}$.",
        "no_balance": "Insufficient balance.",
        "no_wallet": "Complete registration and choose a wallet first.",
        "no_stock": "No stock images yet.",
        "banned": "Your account is suspended.",
        "need_access": "Your account needs a valid access code before using the bot. Send /start to begin.",
        "cancel": "Cancelled.",
        "stored": "Your message was saved to the inbox.",
        "invalid_number": "Enter a valid amount in cents.",
        "share_prompt": "Share your referral link with friends to earn a reward.",
    },
}


def lang_of(code: str | None) -> str:
    """اللغة المستخدمة، مع الرجوع للعربية عند أي قيمة غير معروفة."""
    return code if code in T else AR


def points_text(lang: str | None, count: int) -> str:
    """عدد النقاط بصيغة عربية صحيحة (نقطة / نقطتان / نقاط)."""
    count = int(count)
    if lang_of(lang) == EN:
        return f"{count} point" if count == 1 else f"{count} points"
    if count == 1:
        return "نقطة واحدة"
    if count == 2:
        return "نقطتان"
    if 3 <= count <= 10:
        return f"{count} نقاط"
    return f"{count} نقطة"


def tr(lang: str | None, key: str, **kwargs: Any) -> str:
    """نص مترجم مع تعبئة المتغيرات."""
    template = T[lang_of(lang)].get(key)
    if template is None:
        raise KeyError(f"مفتاح ترجمة غير موجود: {key}")
    return template.format(**kwargs) if kwargs else template
