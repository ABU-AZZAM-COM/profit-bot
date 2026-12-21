"""كل النصوص التي يراها المستخدم — العربية والإنجليزية.

مفاتيح اللغتين مطابقة تماماً (يتحقق من ذلك اختبار) لتفادي رسائل ناقصة.
"""

from typing import Any

AR = "ar"
EN = "en"

T: dict[str, dict[str, str]] = {
    AR: {
        # -- شاشات التسجيل -------------------------------------------------
        "start_title": "أهلاً بك 👋",
        "start_body": (
            "هذا بوت يجمع صوراً مقابل مكافآت.\n"
            "سجّل في 4 خطوات سريعة ثم ابدأ كسب رصيدك."
        ),
        "start_cta": "ابدأ",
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
        "terms_title": "شروط الاشتراك",
        "terms_body": (
            "• لا تُقبل الصور المعمولة بالذكاء الاصطناعي.\n"
            "• لا تُقبل الصور ذات الجودة المنخفضة.\n"
            "• لا تُقبل الصور الفارغة.\n"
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
        "start_title": "Welcome 👋",
        "start_body": (
            "This bot collects photos in exchange for rewards.\n"
            "Register in 4 quick steps, then start earning."
        ),
        "start_cta": "Start",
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
        "terms_title": "Subscription terms",
        "terms_body": (
            "• AI-generated images are not accepted.\n"
            "• Low-quality images are not accepted.\n"
            "• Empty images are not accepted.\n"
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
