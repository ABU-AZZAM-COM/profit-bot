"""شاشات البوت وأزراره — بناة موحّدون لكل الواجهة.

قواعد التصميم المطبّقة هنا:
- كل شاشة عنوان واحد + جسم + صف أزرار، وتسميات موحّدة («القائمة» للأئ%。
- كل شاشة بعد التسجيل فيها طريق رجوع إلى القائمة؛ وشاشات التسجيل فيها «رجوع» للخطوة السابقة.
- الأزرار تُبنى من `i18n` فتتبدّل بلغتها بالكامل.
"""

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup

from i18n import points_text, tr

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

STATUS_ICON = {"pending": "⏳", "accepted": "✅", "rejected": "❌"}
WITHDRAWAL_ICON = {"requested": "🕒", "paid": "💸", "rejected": "↩️"}
STATUS_KEY = {"pending": "status_pending", "accepted": "status_accepted", "rejected": "status_rejected"}
WITHDRAWAL_KEY = {"requested": "wd_requested", "paid": "wd_paid", "rejected": "wd_rejected"}


# لوحة الأوامر السريعة أسفل المحادثة: (أيقونة، مفتاح التسمية، الفعل)
KEYBOARD_ROWS = (
    (("🏠", "btn_menu", "menu"), ("💰", "btn_balance", "balance")),
    (("⬆️", "btn_upload", "upload"), ("📝", "btn_caption", "caption")),
    (("👤", "btn_account", "account"), ("🏦", "btn_withdraw", "withdraw")),
    (("❓", "btn_help", "help"),),
)


def main_keyboard(lang: str) -> ReplyKeyboardMarkup:
    """لوحة أوامر سريعة ثابتة للوصول إلى الأزرار بنقرة واحدة."""
    return ReplyKeyboardMarkup(
        [[f"{icon} {tr(lang, key)}" for icon, key, _ in row] for row in KEYBOARD_ROWS],
        resize_keyboard=True,
        one_time_keyboard=False,
        input_field_placeholder=tr(lang, "keyboard_placeholder"),
    )


def keyboard_action(text: str, lang: str) -> str | None:
    """يرجع الفعل المقابل لزر اللوحة السريعة (أو None إن لم يكن زراً)."""
    text = (text or "").strip()
    for row in KEYBOARD_ROWS:
        for icon, key, action in row:
            if text == f"{icon} {tr(lang, key)}":
                return action
    return None


def keyboard_actions() -> list[str]:
    """كل أفعال لوحة الأوامر السريعة — تُستخدم للتحقق من الأزرار المسجّلة."""
    return [action for row in KEYBOARD_ROWS for _, _, action in row]


def step_label(lang: str, step: str) -> str:
    """تسمية الخطوة الحالية مثل «الخطوة 2/4 — المحفظة»."""
    index = WIZARD_STEPS.index(step) + 1
    return tr(lang, "step", n=index, total=len(WIZARD_STEPS), name=tr(lang, STEP_TITLE_KEY[step]))


def progress_bar(done: int, total: int, width: int = 5) -> str:
    """شريط تقدّم نصي: ▰▰▱▱▱."""
    if total <= 0:
        return ""
    filled = min(width, round(width * done / total))
    return "▰" * filled + "▱" * (width - filled)


def menu_button(lang: str) -> InlineKeyboardButton:
    """زر العودة إلى القائمة — التسمية موحّدة في كل الشاشات."""
    return InlineKeyboardButton(f"↩️ {tr(lang, 'btn_menu')}", callback_data="menu")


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


def _wallet_buttons(lang: str) -> list[InlineKeyboardButton]:
    return [
        InlineKeyboardButton(f"{icon} {tr(lang, label_key)}", callback_data=f"wallet:{key}")
        for key, icon, label_key in WALLETS
    ]


# ---------------------------------------------------------------- شاشات التسجيل


def access_code_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    """شاشة كود الدخول — بلا أزرار: المستخدم يكتب الرمز فقط."""
    text = f"🔑 {tr(lang, 'access_title')}\n\n{tr(lang, 'access_body')}"
    return text, InlineKeyboardMarkup([])


def start_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    text = (
        f"⭐ {tr(lang, 'start_title')}\n\n"
        f"{tr(lang, 'start_body')}\n\n"
        f"{tr(lang, 'start_consent')}"
    )
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton(f"✅ {tr(lang, 'start_cta')}", callback_data="start")]]
    )
    return text, keyboard


def language_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    text = f"🌐 {tr(lang, 'lang_title')}\n\n{step_label(lang, 'language')}"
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
    text = f"💳 {tr(lang, 'wallet_title')}\n\n{step_label(lang, 'wallet')}"
    keyboard = InlineKeyboardMarkup(_rows(_wallet_buttons(lang), width=2) + [_nav_row(lang, back_to="language")])
    return text, keyboard


def address_screen(lang: str, back_to: str = "wallet", wallet_type: str = "") -> tuple[str, InlineKeyboardMarkup]:
    prompt_key = {
        "paypal": "address_prompt_paypal",
        "shamcash": "address_prompt_shamcash",
        "google": "address_prompt_google",
    }.get(wallet_type, "address_body")
    text = (
        f"✍️ {tr(lang, 'address_title')}\n\n"
        f"{step_label(lang, 'address')}\n\n"
        f"{tr(lang, prompt_key)}"
    )
    keyboard = InlineKeyboardMarkup([_nav_row(lang, back_to=back_to, cancel=True)])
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


def cancelled_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    text = f"🚫 {tr(lang, 'cancelled')}"
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton(f"▶️ {tr(lang, 'restart')}", callback_data="start")]]
    )
    return text, keyboard


# ---------------------------------------------------------------- القائمة والشاشات الفرعية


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
            [InlineKeyboardButton(f"❓ {tr(lang, 'btn_help')}", callback_data="act:help")],
        ]
    )
    return text, keyboard


def upload_screen(lang: str, label: str = "") -> tuple[str, InlineKeyboardMarkup]:
    if label:
        body = tr(lang, "upload_after_pick", label=label)
    else:
        body = tr(lang, "upload_body")
    text = f"⬆️ {tr(lang, 'upload_title')}\n\n{body}\n\n{tr(lang, 'upload_warning')}"
    return text, InlineKeyboardMarkup([[menu_button(lang)]])


def describe_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    """طلب وصف قصير للصورة (شرط لاحتساب نقاطها)."""
    text = f"✍️ {tr(lang, 'describe_title')}\n\n{tr(lang, 'describe_body')}"
    return text, InlineKeyboardMarkup([[menu_button(lang)]])


def gender_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    """الخطوة الأولى: تحديد نوع الشخص، لتحديد الأقسام المخصّصة."""
    text = f"🚻 {tr(lang, 'gender_title')}\n\n{tr(lang, 'gender_body')}"
    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(f"👨 {tr(lang, 'btn_male')}", callback_data="gender:male"),
                InlineKeyboardButton(f"👩 {tr(lang, 'btn_female')}", callback_data="gender:female"),
            ],
            [menu_button(lang)],
        ]
    )
    return text, keyboard


def theme_picker_screen(lang: str, themes: list[dict]) -> tuple[str, InlineKeyboardMarkup]:
    """المستوى الأول: أزرار المجموعات (طبيعة، أسواق، أشخاص، صور جريئة...)."""
    text = f"📸 {tr(lang, 'category_title')}\n\n{tr(lang, 'theme_body')}"
    rows = []
    for theme in themes:
        if theme["points_min"] == theme["points_max"]:
            points_text = tr(lang, "category_points_single", points=theme["points_min"])
        else:
            points_text = tr(
                lang, "category_points_range", min=theme["points_min"], max=theme["points_max"]
            )
        rows.append(
            [
                InlineKeyboardButton(
                    f"{theme['icon']} {theme['title']} — {points_text}",
                    callback_data=f"theme:{theme['key']}",
                )
            ]
        )
    rows.append([menu_button(lang)])
    return text, InlineKeyboardMarkup(rows)


def category_picker_screen(
    lang: str,
    categories: list[dict],
    per_dollar: int,
    usage: dict[str, int] | None = None,
    theme_title: str = "",
    sent: list[str] | None = None,
) -> tuple[str, InlineKeyboardMarkup]:
    """المستوى الثاني: أنواع المجموعة المختارة."""
    usage = usage or {}
    sent = sent or []
    text = (
        f"📸 {tr(lang, 'category_title')}"
        + (f" — {theme_title}" if theme_title else "")
        + f"\n\n{tr(lang, 'category_body', per_dollar=per_dollar)}"
    )
    rows: list[list[InlineKeyboardButton]] = []
    for category in categories:
        label = f"{category['icon']} {category['label_ar' if lang == 'ar' else 'label_en']}"
        if category["points_min"] == category["points_max"]:
            points_text = tr(lang, "category_points_single", points=category["points_min"])
        else:
            points_text = tr(
                lang,
                "category_points_range",
                min=category["points_min"],
                max=category["points_max"],
            )
        limit = category["daily_limit"]
        if limit:
            points_text += f" · {usage.get(category['key'], 0)}/{limit}"
        if category["key"] in sent:
            points_text = tr(lang, "category_locked")
        rows.append(
            [InlineKeyboardButton(f"{label} — {points_text}", callback_data=f"cat:{category['key']}")]
        )
    rows.append([menu_button(lang)])
    return text, InlineKeyboardMarkup(rows)


def caption_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    text = f"📝 {tr(lang, 'caption_title')}\n\n{tr(lang, 'caption_body')}"
    return text, InlineKeyboardMarkup([[menu_button(lang)]])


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
    return text, InlineKeyboardMarkup([[menu_button(lang)]])


def help_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    text = f"❓ {tr(lang, 'help_title')}\n\n{tr(lang, 'help_body')}"
    return text, InlineKeyboardMarkup([[menu_button(lang)]])


def wallet_change_screen(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    text = f"💳 {tr(lang, 'wallet_change_title')}\n\n{tr(lang, 'wallet_change_body')}"
    keyboard = InlineKeyboardMarkup(_rows(_wallet_buttons(lang), width=2) + [[menu_button(lang)]])
    return text, keyboard


def balance_screen(
    lang: str,
    *,
    balance_cents: int,
    points: int,
    per_dollar: int,
    minimum_cents: int,
    accepted: int,
    rejected: int,
    pending: int,
    referrals: int,
    referrals_needed: int,
    wallet: str,
) -> tuple[str, InlineKeyboardMarkup]:
    body = tr(
        lang,
        "balance_body",
        balance=f"{balance_cents / 100:.2f}",
        points=points,
        per_dollar=per_dollar,
        minimum=f"{minimum_cents / 100:.2f}",
        a=accepted,
        r=rejected,
        p=pending,
        ref=referrals,
        need=referrals_needed,
        wallet=wallet,
    )
    text = f"💰 {tr(lang, 'balance_title')}\n\n{body}"
    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(f"👤 {tr(lang, 'btn_account')}", callback_data="act:account")],
            [menu_button(lang)],
        ]
    )
    return text, keyboard


def account_screen(
    lang: str,
    *,
    balance_cents: int,
    points: int,
    per_dollar: int,
    minimum_cents: int,
    accepted: int,
    rejected: int,
    pending: int,
    tasks: list[dict],
    withdrawals: list[dict],
    wallet: str,
    address: str,
    daily_usage: list[str] | None = None,
) -> tuple[str, InlineKeyboardMarkup]:
    status_icon = {"pending": "⏳", "accepted": "✅", "rejected": "❌"}
    lines = []
    for task in tasks:
        icon = status_icon.get(task["status"], "•")
        label = tr(lang, STATUS_KEY.get(task["status"], "status_pending"))
        category = f" · {task['category']}" if task.get("category") else ""
        task_points = (
            f" · {points_text(lang, task.get('points', 0))}" if task.get("points") else ""
        )
        line = f"{icon} {task['id'][:8]} — {label}{category}{task_points}"
        if task["status"] == "rejected" and task["reviewer_note"]:
            line += f" — {task['reviewer_note']}"
        lines.append(line)

    withdrawal_lines = [
        f"{WITHDRAWAL_ICON.get(item['status'], '•')} #{item['id']} — "
        f"{item['amount_cents'] / 100:.2f}$ — {tr(lang, WITHDRAWAL_KEY.get(item['status'], 'wd_requested'))}"
        for item in withdrawals
    ]

    daily = daily_usage or []
    daily_text = (
        tr(lang, "daily_usage_title") + "\n" + "\n".join(daily)
        if daily
        else tr(lang, "daily_usage_none")
    )

    body = tr(
        lang,
        "account_body",
        balance=f"{balance_cents / 100:.2f}",
        points=points,
        per_dollar=per_dollar,
        minimum=f"{minimum_cents / 100:.2f}",
        wallet=wallet,
        address=address or "—",
        summary=tr(lang, "account_summary", a=accepted, r=rejected, p=pending),
        tasks=f"{tr(lang, 'account_tasks')}\n" + ("\n".join(lines) if lines else tr(lang, "account_no_tasks")),
        withdrawals=f"{tr(lang, 'account_withdrawals')}\n"
        + ("\n".join(withdrawal_lines) if withdrawal_lines else tr(lang, "account_no_withdrawals")),
        daily=daily_text,
    )
    text = f"👤 {tr(lang, 'account_title')}\n\n{body}"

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
            InlineKeyboardButton(f"💳 {tr(lang, 'btn_change_wallet')}", callback_data="act:change_wallet"),
        ]
    )
    rows.append([menu_button(lang)])
    return text, InlineKeyboardMarkup(rows)
