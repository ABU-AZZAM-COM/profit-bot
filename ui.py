"""شاشات البوت وأزراره — بناة موحّدون لكل الواجهة.

كل شاشة دالة تُرجع (النص، لوحة الأزرار)، واللغة تُمرَّر صريحةً ليسهل اختبارها
دون الحاجة لرسائل تليجرام حقيقية. الأزرار تُبنى من `i18n` فتتبدّل بلغتها.
"""

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from i18n import tr

# خطوات المعالج بالترتيب — يُشتق منها زر الرجوع وتسمية الخطوة.
WIZARD_STEPS = ("language", "wallet", "address", "terms")

# (مفتاح المحفظة، الأيقونة، مفتاح التسمية)
WALLETS = (
    ("paypal", "🅿️", "wallet_paypal"),
    ("shamcash", "💵", "wallet_shamcash"),
    ("google", "📱", "wallet_google"),
)

STEP_TITLE_KEY = {
    "language": "step_language",
    "wallet": "step_wallet",
    "address": "step_address",
    "terms": "step_terms",
}


def step_label(lang: str, step: str) -> str:
    """تسمية الخطوة الحالية مثل «الخطوة 2/4 — المحفظة»."""
    index = WIZARD_STEPS.index(step) + 1
    return tr(
        lang,
        "step",
        n=index,
        total=len(WIZARD_STEPS),
        name=tr(lang, STEP_TITLE_KEY[step]),
    )


def _nav_row(lang: str, back_to: str | None = None, cancel: bool = False) -> list[InlineKeyboardButton]:
    row: list[InlineKeyboardButton] = []
    if back_to:
        row.append(InlineKeyboardButton(f"↩️ {tr(lang, 'btn_back')}", callback_data=f"back:{back_to}"))
    if cancel:
        row.append(InlineKeyboardButton(f"✖️ {tr(lang, 'btn_cancel')}", callback_data="cancel"))
    return row


def _rows(buttons: list[InlineKeyboardButton], width: int = 2) -> list[list[InlineKeyboardButton]]:
    """يرصّ الأزرار في صفوف بعرض محدد."""
    return [buttons[index : index + width] for index in range(0, len(buttons), width)]


# ---------------------------------------------------------------- الشاشات


def start_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    text = f"⭐ {tr(lang, 'start_title')}\n\n{tr(lang, 'start_body')}"
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton(f"▶️ {tr(lang, 'start_cta')}", callback_data="start")]]
    )
    return text, keyboard


def language_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    text = f"{tr(lang, 'lang_title')}\n\n{step_label(lang, 'language')}"
    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🇸🇦 " + tr(lang, "lang_ar"), callback_data="lang:ar"),
                InlineKeyboardButton("🇬🇧 " + tr(lang, "lang_en"), callback_data="lang:en"),
            ]
        ]
    )
    return text, keyboard


def wallet_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    text = f"{tr(lang, 'wallet_title')}\n\n{step_label(lang, 'wallet')}"
    buttons = [
        InlineKeyboardButton(f"{icon} {tr(lang, label_key)}", callback_data=f"wallet:{key}")
        for key, icon, label_key in WALLETS
    ]
    keyboard = InlineKeyboardMarkup(_rows(buttons, width=2) + [_nav_row(lang, back_to="language")])
    return text, keyboard


def address_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    text = (
        f"💳 {tr(lang, 'address_title')}\n\n"
        f"{step_label(lang, 'address')}\n\n"
        f"{tr(lang, 'address_body')}"
    )
    keyboard = InlineKeyboardMarkup([_nav_row(lang, back_to="wallet", cancel=True)])
    return text, keyboard


def terms_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    text = f"📜 {tr(lang, 'terms_title')}\n\n{step_label(lang, 'terms')}\n\n{tr(lang, 'terms_body')}"
    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(f"✅ {tr(lang, 'agree')}", callback_data="agree")],
            _nav_row(lang, back_to="address"),
        ]
    )
    return text, keyboard


def menu_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    text = f"🏠 {tr(lang, 'menu_title')}\n\n{tr(lang, 'menu_body')}"
    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(f"⬆️ {tr(lang, 'btn_upload')}", callback_data="act:upload"),
                InlineKeyboardButton(f"📝 {tr(lang, 'btn_caption')}", callback_data="act:caption"),
            ],
            [
                InlineKeyboardButton(f"👤 {tr(lang, 'btn_account')}", callback_data="act:account"),
                InlineKeyboardButton(f"💰 {tr(lang, 'btn_balance')}", callback_data="act:balance"),
            ],
            [InlineKeyboardButton(f"🏦 {tr(lang, 'btn_withdraw')}", callback_data="act:withdraw")],
        ]
    )
    return text, keyboard


def upload_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    text = f"⬆️ {tr(lang, 'upload_title')}\n\n{tr(lang, 'upload_body')}"
    keyboard = InlineKeyboardMarkup([_nav_row(lang, back_to="menu", cancel=True)])
    return text, keyboard


def caption_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    text = f"📝 {tr(lang, 'caption_title')}\n\n{tr(lang, 'caption_body')}"
    keyboard = InlineKeyboardMarkup([_nav_row(lang, back_to="menu", cancel=True)])
    return text, keyboard


def withdraw_screen(lang: str, balance_cents: int, minimum_cents: int) -> tuple[str, InlineKeyboardMarkup]:
    text = (
        f"🏦 {tr(lang, 'withdraw_title')}\n\n"
        + tr(
            lang,
            "withdraw_body",
            balance=f"{balance_cents / 100:.2f}",
            minimum=f"{minimum_cents / 100:.2f}",
        )
    )
    keyboard = InlineKeyboardMarkup([_nav_row(lang, back_to="menu", cancel=True)])
    return text, keyboard


def balance_screen(
    lang: str,
    *,
    balance_cents: int,
    accepted: int,
    rejected: int,
    pending: int,
    referrals: int,
    referrals_needed: int,
    wallet: str,
    link: str,
) -> tuple[str, InlineKeyboardMarkup]:
    text = (
        f"💰 {tr(lang, 'balance_title')}\n\n"
        + tr(
            lang,
            "balance_body",
            balance=f"{balance_cents / 100:.2f}",
            a=accepted,
            r=rejected,
            p=pending,
            ref=referrals,
            need=referrals_needed,
            wallet=wallet,
            link=link,
        )
    )
    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(f"👤 {tr(lang, 'btn_account')}", callback_data="act:account"),
                InlineKeyboardButton(f"🔗 {tr(lang, 'btn_share')}", callback_data="share"),
            ],
            _nav_row(lang, back_to="menu"),
        ]
    )
    return text, keyboard


def account_screen(
    lang: str,
    *,
    balance_cents: int,
    accepted: int,
    rejected: int,
    pending: int,
    tasks: list[dict],
    withdrawals: list[dict],
    wallet: str,
) -> tuple[str, InlineKeyboardMarkup]:
    status_key = {
        "pending": "status_pending",
        "accepted": "status_accepted",
        "rejected": "status_rejected",
    }
    withdrawal_key = {
        "requested": "wd_requested",
        "paid": "wd_paid",
        "rejected": "wd_rejected",
    }

    lines = []
    for task in tasks:
        line = f"• {task['id'][:8]} — {tr(lang, status_key.get(task['status'], 'status_pending'))} — {task['kind']}"
        if task["status"] == "rejected" and task["reviewer_note"]:
            line += f" — {task['reviewer_note']}"
        lines.append(line)

    withdrawal_lines = [
        f"• #{item['id']} — {item['amount_cents'] / 100:.2f}$ — "
        f"{tr(lang, withdrawal_key.get(item['status'], 'wd_requested'))}"
        for item in withdrawals
    ]

    body = (
        f"👤 {tr(lang, 'account_title')}\n\n"
        + tr(
            lang,
            "account_body",
            balance=f"{balance_cents / 100:.2f}",
            wallet=wallet,
            summary=tr(lang, "account_summary", a=accepted, r=rejected, p=pending),
            tasks=f"{tr(lang, 'account_tasks')}\n" + ("\n".join(lines) if lines else tr(lang, "account_no_tasks")),
            withdrawals=f"{tr(lang, 'account_withdrawals')}\n"
            + ("\n".join(withdrawal_lines) if withdrawal_lines else tr(lang, "account_no_withdrawals")),
        )
    )

    rows: list[list[InlineKeyboardButton]] = []
    for task in tasks:
        if task["status"] == "rejected":
            rows.append(
                [
                    InlineKeyboardButton(
                        f"🔄 {tr(lang, 'btn_recheck')} {task['id'][:8]}",
                        callback_data=f"recheck:{task['id']}",
                    )
                ]
            )
    rows.append(
        [
            InlineKeyboardButton(f"🔗 {tr(lang, 'btn_share')}", callback_data="share"),
            InlineKeyboardButton(f"↩️ {tr(lang, 'btn_menu')}", callback_data="menu"),
        ]
    )
    return body, InlineKeyboardMarkup(rows)


def wallet_picker_screen(lang: str, *, balance_cents: int) -> tuple[str, InlineKeyboardMarkup]:
    """شاشة تغيير المحفظة من داخل «حسابي»."""
    text = (
        f"💳 {tr(lang, 'wallet_title')}\n\n"
        f"{tr(lang, 'account_body', balance=f"{balance_cents / 100:.2f}", wallet='', summary='', tasks='', withdrawals='')}"
    )
    buttons = [
        InlineKeyboardButton(f"{icon} {tr(lang, label_key)}", callback_data=f"wallet:{key}")
        for key, icon, label_key in WALLETS
    ]
    keyboard = InlineKeyboardMarkup(_rows(buttons, width=2) + [_nav_row(lang, back_to="menu")])
    return text, keyboard


def cancelled_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    text = f"🚫 {tr(lang, 'cancelled')}"
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton(f"▶️ {tr(lang, 'restart')}", callback_data="start")]]
    )
    return text, keyboard
