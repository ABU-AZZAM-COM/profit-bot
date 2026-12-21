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
        "address_prompt_shamcash": "أرسل كود حساب شام كاش (32 حرفاً) الذي تريد استلام الأرباح عليه — انسخه كاملاً من التطبيق أو من أسفل رمز QR.",
        "address_prompt_google": "أرسل بريد حساب Google الذي تريد استلام الأرباح عليه.",
        "address_invalid": "❌ {reason}\nأرسل الحساب مرة أخرى بالطريقة الصحيحة.",
        "address_reason_empty": "لم تصلني أي بيانات.",
        "address_reason_paypal_email": "أرسل بريداً إلكترونياً صحيحاً مثل name@example.com.",
        "address_reason_google_email": "أرسل بريد حساب Google الصحيح مثل name@gmail.com.",
        "address_reason_shamcash_format": "كود حساب شام كاش غير صحيح: يجب أن يكون 32 حرفاً (أرقام وحروف a-f). انسخه كاملاً من التطبيق.",
        "terms_title": "شروط الاشتراك",
        "terms_body": (
            "• لا تُقبل الصور المعمولة بالذكاء الاصطناعي.\n"
            "• لا تُقبل الصور ذات الجودة المنخفضة.\n"
            "• لا تُقبل الصور الفارغة.\n"
            "• تُستخدم صورك لتحسين نماذج الذكاء الاصطناعي، وتُحذف تلقائياً خلال يومين.\n"
            "• تُراجع الصور من لوحة التحكم، وقد تُرفض؛ يمكنك طلب «إعادة المراجعة».\n"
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
        "help_title": "كيف تستخدم البوت",
        "help_body": (
            "1) من «إرسال صورة» أرسل صورة وسيراجعها المالك.\n"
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
        # -- شاشات فرعية ------------------------------------------------------
        "upload_title": "إرسال صورة",
        "upload_body": "أرسل الصورة الآن إلى بوت تليجرام، وسيراجعها المالك من لوحة التحكم.",
        "caption_title": "وصف صورة",
        "caption_body": "اكتب وصفاً واضحاً للصورة المرسلة لك، وسيُضاف الوصف كمهمة.",
        "balance_title": "رصيدك",
        "balance_body": (
            "الرصيد: {balance}$\n"
            "مقبولة: {a} | مرفوضة: {r} | قيد المراجعة: {p}\n"
            "الإحالات: {ref}/{need}\n"
            "محفظتك: {wallet}\n"
            "رابط الدعوة: {link}"
        ),
        "account_title": "حسابي",
        "account_body": (
            "الرصيد: {balance}$\n"
            "محفظتك: {wallet}\n"
            "{summary}\n\n"
            "{tasks}\n\n"
            "{withdrawals}"
        ),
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
        "accepted": "تم قبول المهمة وأضفنا {amount}$ لرصيدك.",
        "rejected": "تم رفض المهمة. يمكنك طلب «إعادة المراجعة» من «حسابي».",
        "rejected_reason": "تم رفض المهمة: {reason}. يمكنك طلب «إعادة المراجعة» من «حسابي».",
        "reopened": "أُعيدت المهمة للمراجعة.",
        "withdraw_done": "تم تسجيل طلب السحب.",
        "min_withdraw": "الحد الأدنى للسحب {amount}$.",
        "no_balance": "رصيدك غير كافٍ.",
        "no_wallet": "أكمل التسجيل واختر محفظة أولاً.",
        "no_stock": "لا توجد صور في المخزون بعد.",
        "banned": "حسابك موقوف.",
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
            "• Images are reviewed from the dashboard and may be rejected; "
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
        "help_title": "How to use the bot",
        "help_body": (
            "1) 'Upload photo' sends a photo for the owner to review.\n"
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
        # -- Sub screens -------------------------------------------------------
        "upload_title": "Upload a photo",
        "upload_body": "Send the photo to the Telegram bot now; the owner reviews it from the dashboard.",
        "caption_title": "Describe a photo",
        "caption_body": "Write a clear description for the photo you were sent; it becomes a task.",
        "balance_title": "Your balance",
        "balance_body": (
            "Balance: {balance}$\n"
            "Accepted: {a} | Rejected: {r} | Pending: {p}\n"
            "Referrals: {ref}/{need}\n"
            "Wallet: {wallet}\n"
            "Referral link: {link}"
        ),
        "account_title": "My account",
        "account_body": (
            "Balance: {balance}$\n"
            "Wallet: {wallet}\n"
            "{summary}\n\n"
            "{tasks}\n\n"
            "{withdrawals}"
        ),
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
        "accepted": "Task accepted, {amount}$ added to your balance.",
        "rejected": "Task rejected. You can request a 'Recheck' from My account.",
        "rejected_reason": "Task rejected: {reason}. You can request a 'Recheck' from My account.",
        "reopened": "Task reopened for review.",
        "withdraw_done": "Withdrawal request recorded.",
        "min_withdraw": "Minimum withdrawal is {amount}$.",
        "no_balance": "Insufficient balance.",
        "no_wallet": "Complete registration and choose a wallet first.",
        "no_stock": "No stock images yet.",
        "banned": "Your account is suspended.",
        "cancel": "Cancelled.",
        "stored": "Your message was saved to the inbox.",
        "invalid_number": "Enter a valid amount in cents.",
        "share_prompt": "Share your referral link with friends to earn a reward.",
    },
}


def lang_of(code: str | None) -> str:
    """اللغة المستخدمة، مع الرجوع للعربية عند أي قيمة غير معروفة."""
    return code if code in T else AR


def tr(lang: str | None, key: str, **kwargs: Any) -> str:
    """نص مترجم مع تعبئة المتغيرات."""
    template = T[lang_of(lang)].get(key)
    if template is None:
        raise KeyError(f"مفتاح ترجمة غير موجود: {key}")
    return template.format(**kwargs) if kwargs else template
