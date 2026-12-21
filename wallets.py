"""التحقق من صحة بيانات المحفظة قبل حفظها.

لكل محفظة مدقّق مستقل يرجع سبب الرفض (مفتاح ترجمة) أو None إذا كانت البيانات
صالحة. تُستدعى من `bot_adapter` قبل حفظ العنوان، فيرفض الإدخال الخاطئ ويطلب
إعادة المحاولة دون أن يتقدّم المستخدم في التسجيل.
"""

import re

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")

# كود حساب شام كاش: 32 حرفاً هكساديسيمل (كما يظهر أسفل رمز QR في التطبيق).
SHAMCASH_RE = re.compile(r"^[0-9a-f]{32}$")


def validate_paypal(address: str) -> str | None:
    """PayPal: بريد إلكتروني."""
    address = address.strip()
    if not address:
        return "empty"
    if not EMAIL_RE.match(address):
        return "paypal_email"
    return None


def validate_google(address: str) -> str | None:
    """محفظة جوجل: بريد حساب Google."""
    address = address.strip()
    if not address:
        return "empty"
    if not EMAIL_RE.match(address):
        return "google_email"
    return None


def validate_shamcash(address: str) -> str | None:
    """شام كاش: كود حساب من 32 حرفاً هكساديسيمل."""
    address = normalize("shamcash", address)
    if not address:
        return "empty"
    if not SHAMCASH_RE.match(address):
        return "shamcash_format"
    return None


def normalize(wallet_type: str, address: str) -> str:
    """توحيد صيغة المدخل قبل التحقق والحفظ (حروف صغيرة، بلا مسافات)."""
    text = address.strip()
    if wallet_type == "shamcash":
        return text.lower().replace(" ", "").replace("-", "")
    return text


VALIDATORS = {
    "paypal": validate_paypal,
    "shamcash": validate_shamcash,
    "google": validate_google,
}


def validate(wallet_type: str, address: str) -> str | None:
    """يرجع سبب الرفض (أو None) — wallets غير معروفة تُقبل كما هي."""
    checker = VALIDATORS.get(wallet_type)
    if checker is None:
        return None
    return checker(address)
