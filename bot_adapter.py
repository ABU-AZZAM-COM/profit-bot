"""مكيّف بوت BotFather: تسجيل، مهام، مراجعة، سحب، وأوامر تحكم للمالك."""

import json
import logging
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from config import (
    BOT_TOKEN,
    FORWARD_CHAT_ID,
    MIN_WITHDRAWAL_CENTS,
    OWNER_IDS,
    REFERRALS_PER_REWARD,
)
import store

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s", level=logging.INFO
)
# تمنع تسجيل عناوين طلبات Telegram التي تحتوي التوكن في السجلات.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
log = logging.getLogger("bot")

# حالات المحادثة
LANGUAGE, WALLET, WALLET_ADDRESS, TERMS, MENU, AWAIT_CAPTION, AWAIT_WITHDRAW = range(7)

WALLETS = {"paypal": "PayPal", "shamcash": "شام كاش", "google": "محفظة جوجل"}

T = {
    "ar": {
        "welcome": "أهلاً بك! هذا بوت collects صور مقابل مكافآت.",
        "step": "الخطوة {n}/4 — {name}",
        "step_language": "اللغة",
        "step_wallet": "المحفظة",
        "step_address": "عنوان المحفظة",
        "step_terms": "الشروط",
        "language_hint": "اختر لغتك:",
        "wallet_hint": "اختر المحفظة التي ستستلم عليها أرباحك:",
        "address_hint": "أدخل عنوان محفظتك (البريد أو رقم الحساب):",
        "back": "السابق",
        "restart": "إعادة من البداية",
        "done_language": "تم حفظ اللغة.",
        "done_wallet": "تم اختيار المحفظة.",
        "done_address": "تم حفظ عنوان المحفظة.",
        "done_registration": "تم إكمال التسجيل.",
        "language_done": "تم اختيار العربية. اختر المحفظة التيستلم عليها أرباحك:",
        "wallet_done": "أدخل عنوان محفظتك (البريد أو رقم الحساب):",
        "terms": (
            "شروط الاشتراك:\n"
            "- لا تقبل الصور المعمولة بواسطة الذكاء الاصطناعي.\n"
            "- لا تقبل الصور ذات الجودة المنخفضة.\n"
            "- لا تقبل الصور التي لا تحوي شيء.\n"
            "- تُراجع صورك من لوحة التحكم، وقد تُرفض؛ يمكنك الضغط على «إعادة المراجعة» لطلب مراجعة أخرى.\n"
            "- نرسل لك صوراً لتكتب شرحاً لها فقط.\n"
            "- لا يمكن السحب قبل الوصول إلى 5$ تقريباً.\n"
            "بالضغط على «موافق» أنت توافق على هذه الشروط."
        ),
        "menu": "حسابك جاهز. اختر ما تريد:",
        "upload_hint": "أرسل الصورة الآن للمراجعة.",
        "caption_hint": "اكتب شرحاً لهذه الصورة:",
        "withdraw_hint": "أدخل المبلغ بالسنتات (مثال: 500 = 5$):",
        "balance": "رصيدك: {balance}$\nمقبولة: {a}\nمرفوضة: {r}\nقيد المراجعة: {p}\nإحالاتك: {ref}/{need}\nرابطك: {link}",
        "submitted": "تم إرسال المهمة للمراجعة.",
        "accepted": "تم قبول المهمة وأضفنا {amount}$ لرصيدك.",
        "rejected": "تم رفض المهمة. يمكنك الضغط على «إعادة المراجعة» من «حسابي».",
        "reopened": "أُعيدت المهمة للمراجعة.",
        "withdraw_done": "تم تسجيل طلب السحب.",
        "min_withdraw": "الحد الأدنى للسحب {amount}$.",
        "no_balance": "رصيدك غير كافٍ.",
        "no_wallet": "أكمل التسجيل واختر محفظة أولاً.",
        "no_stock": "لا توجد صور في المخزون بعد.",
        "banned": "حسابك موقوف.",
        "cancel": "أُلغي.",
        "stored": "حُفظت رسالتك في صندوق الوارد.",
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
        "rejected_reason": "تم رفض المهمة: {reason}. يمكنك الضغط على «إعادة المراجعة» من «حسابي».",
    },
    "en": {
        "welcome": "Welcome! Let's set up your account step by step.",
        "step": "Step {n}/4 — {name}",
        "step_language": "Language",
        "step_wallet": "Wallet",
        "step_address": "Wallet address",
        "step_terms": "Terms",
        "language_hint": "Choose your language:",
        "wallet_hint": "Choose the wallet you want to receive your earnings on:",
        "address_hint": "Enter your wallet address (email or account number):",
        "back": "Back",
        "restart": "Restart",
        "done_language": "Language saved.",
        "done_wallet": "Wallet selected.",
        "done_address": "Wallet address saved.",
        "done_registration": "Registration complete.",
        "language_done": "English selected. Choose your wallet:",
        "wallet_done": "Enter your wallet address (email or account number):",
        "terms": (
            "Terms:\n"
            "- AI-generated images are not accepted.\n"
            "- Low-quality images are not accepted.\n"
            "- Empty images are not accepted.\n"
            "- Images are reviewed from the dashboard and may be rejected; use 'Recheck' to request another review.\n"
            "- We send you images and you only write a description.\n"
            "- Withdrawal is only available near $5.\n"
            "Press 'Agree' to accept these terms."
        ),
        "menu": "Your account is ready. Choose:",
        "upload_hint": "Send the image now for review.",
        "caption_hint": "Write a description for this image:",
        "withdraw_hint": "Enter amount in cents (e.g. 500 = $5):",
        "balance": "Balance: {balance}$\nAccepted: {a}\nRejected: {r}\nPending: {p}\nReferrals: {ref}/{need}\nLink: {link}",
        "submitted": "Task submitted for review.",
        "accepted": "Task accepted, {amount}$ added to your balance.",
        "rejected": "Task rejected. Use 'Recheck' from My account.",
        "reopened": "Task reopened for review.",
        "withdraw_done": "Withdrawal request recorded.",
        "min_withdraw": "Minimum withdrawal is {amount}$.",
        "no_balance": "Insufficient balance.",
        "no_wallet": "Complete registration and choose a wallet first.",
        "no_stock": "No stock images yet.",
        "banned": "Your account is suspended.",
        "cancel": "Cancelled.",
        "stored": "Your message was saved to the inbox.",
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
        "rejected_reason": "Task rejected: {reason}. Use 'Recheck' from My account.",
    },
}


def _lang(update: Update) -> str:
    user = store.get_user(update.effective_user.id)
    return user["language"] if user and user["language"] in T else "ar"


def _text(update: Update, key: str, **kwargs) -> str:
    return T[_lang(update)][key].format(**kwargs)


def _nav_row(update, include_back: bool = True) -> list[InlineKeyboardButton]:
    row = []
    if include_back:
        row.append(InlineKeyboardButton(_text(update, "back"), callback_data="nav:back"))
    row.append(InlineKeyboardButton(_text(update, "restart"), callback_data="nav:restart"))
    return row


def _step_message(update, number: int, name_key: str, hint_key: str) -> str:
    title = _text(update, "step", n=number, name=_text(update, name_key))
    return f"{title}\n\n{_text(update, hint_key)}"


def _language_keyboard(update) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("العربية", callback_data="lang:ar")],
            [InlineKeyboardButton("English", callback_data="lang:en")],
            _nav_row(update, include_back=False),
        ]
    )


def _wallet_keyboard(update, include_back: bool = True) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(label, callback_data=f"wallet:{key}")]
        for key, label in WALLETS.items()
    ]
    if include_back:
        rows.append(_nav_row(update))
    return InlineKeyboardMarkup(rows)


def _address_keyboard(update) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([_nav_row(update)])


def _terms_keyboard(update) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("موافق / Agree", callback_data="agree")],
            _nav_row(update),
        ]
    )


def _menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("إرسال صورة / Upload", callback_data="do_upload"),
                InlineKeyboardButton("وصف صورة / Caption", callback_data="do_caption"),
            ],
            [
                InlineKeyboardButton("حسابي / Account", callback_data="my_account"),
                InlineKeyboardButton("رصيدي / Balance", callback_data="balance"),
            ],
            [InlineKeyboardButton("سحب / Withdraw", callback_data="do_withdraw")],
        ]
    )


def is_owner(update: Update) -> bool:
    user = update.effective_user
    return bool(user and user.id in OWNER_IDS)


async def require_owner(update: Update) -> bool:
    if is_owner(update):
        return True
    await update.message.reply_text("هذا الأمر مخصص للمالك فقط.")
    return False


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    referred_by = None
    if context.args and context.args[0].lstrip("-").isdigit():
        candidate = int(context.args[0])
        if candidate != user.id and store.get_user(candidate):
            referred_by = candidate
    store.register_user(user.id, user.username, referred_by)
    current = store.get_user(user.id)
    if current and current["banned"]:
        await update.message.reply_text(_text(update, "banned"))
        return ConversationHandler.END
    if current and current["consent_at"]:
        await _show_menu(update, context)
        return MENU
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton("ابدأ / Start", callback_data="begin")]]
    )
    await update.message.reply_text("اضغط «ابدأ» للبدء.", reply_markup=keyboard)
    return LANGUAGE


async def begin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(_text(update, "welcome"))
    await query.message.reply_text(
        "العربية / English",
        reply_markup=InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("العربية", callback_data="lang:ar")],
                [InlineKeyboardButton("English", callback_data="lang:en")],
            ]
        ),
    )
    return LANGUAGE


async def set_language(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    language = query.data.split(":", 1)[1]
    store.set_language(update.effective_user.id, language)
    await query.edit_message_text(_text(update, "language_done"), reply_markup=_wallet_keyboard())
    return WALLET


async def choose_wallet(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    wallet = query.data.split(":", 1)[1]
    if wallet not in WALLETS:
        return WALLET
    context.user_data["wallet_type"] = wallet
    await query.edit_message_text(_text(update, "wallet_done"))
    return WALLET_ADDRESS


async def save_wallet_address(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    address = (update.message.text or "").strip()
    if not address:
        await update.message.reply_text(_text(update, "wallet_done"))
        return WALLET_ADDRESS
    store.set_wallet(update.effective_user.id, context.user_data.get("wallet_type", ""), address)
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton("موافق / Agree", callback_data="agree")]]
    )
    await update.message.reply_text(_text(update, "terms"), reply_markup=keyboard)
    return TERMS


async def agree(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    store.complete_onboarding(update.effective_user.id)
    await query.edit_message_text(_text(update, "menu"), reply_markup=_menu_keyboard())
    return MENU


async def _show_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    target = update.callback_query.message if update.callback_query else update.message
    await target.reply_text(_text(update, "menu"), reply_markup=_menu_keyboard())


async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = store.get_user(update.effective_user.id)
    if not user or not user["consent_at"]:
        await update.message.reply_text(_text(update, "no_wallet"))
        return ConversationHandler.END
    await _show_menu(update, context)
    return MENU


async def do_upload(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    user = store.get_user(update.effective_user.id)
    if user and user["banned"]:
        await query.edit_message_text(_text(update, "banned"))
        return ConversationHandler.END
    await query.edit_message_text(_text(update, "upload_hint"))
    return MENU


async def do_caption(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    user = store.get_user(update.effective_user.id)
    if user and user["banned"]:
        await query.edit_message_text(_text(update, "banned"))
        return ConversationHandler.END
    images = store.list_stock(active_only=True)
    if not images:
        await query.edit_message_text(_text(update, "no_stock"))
        return MENU
    image = images[0]
    context.user_data["caption_stock_id"] = image["id"]
    with open(image["file_path"], "rb") as photo:
        await query.message.reply_photo(photo=photo, caption=_text(update, "caption_hint"))
    return AWAIT_CAPTION


async def save_caption(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = store.get_user(update.effective_user.id)
    if user and user["banned"]:
        await update.message.reply_text(_text(update, "banned"))
        return ConversationHandler.END
    description = (update.message.text or "").strip()
    stock_id = context.user_data.pop("caption_stock_id", None)
    if not stock_id or not description:
        await update.message.reply_text(_text(update, "caption_hint"))
        return AWAIT_CAPTION
    store.create_task(
        user_id=update.effective_user.id,
        kind="caption",
        stock_id=stock_id,
        description=description,
    )
    await update.message.reply_text(_text(update, "submitted"), reply_markup=_menu_keyboard())
    return MENU


async def on_photo_upload(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    current = store.get_user(user.id)
    if not current or not current["consent_at"]:
        return
    if current["banned"]:
        await update.message.reply_text(_text(update, "banned"))
        return
    photo = update.message.photo[-1]
    telegram_file = await context.bot.get_file(photo.file_id)
    suffix = Path(telegram_file.file_path or "").suffix or ".jpg"
    target = store.MEDIA_DIR / f"task_{user.id}_{photo.file_id}{suffix}"
    await telegram_file.download_to_drive(target)
    store.create_task(
        user_id=user.id,
        kind="upload",
        file_path=str(target),
        file_id=photo.file_id,
    )
    store.add_message(
        source="bot",
        chat_id=update.effective_chat.id,
        sender=user.full_name,
        text=update.message.caption or "",
        media_type="photo",
        media_file_id=photo.file_id,
        message_ref=update.message.message_id,
    )
    await update.message.reply_text(_text(update, "submitted"))


async def show_balance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    target = update.callback_query.message if update.callback_query else update.message
    if update.callback_query:
        await update.callback_query.answer()
    user = store.get_user(update.effective_user.id)
    me = await context.bot.get_me()
    link = f"https://t.me/{me.username}?start={update.effective_user.id}"
    summary = store.user_task_summary(update.effective_user.id)
    await target.reply_text(
        _text(
            update,
            "balance",
            balance=f"{user['balance_cents'] / 100:.2f}" if user else "0.00",
            a=summary["accepted"],
            r=summary["rejected"],
            p=summary["pending"],
            ref=user["referral_count"] if user else 0,
            need=REFERRALS_PER_REWARD,
            link=link,
        ),
        reply_markup=_menu_keyboard(),
    )
    return MENU


async def my_account(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    target = update.callback_query.message if update.callback_query else update.message
    if update.callback_query:
        await update.callback_query.answer()
    user = store.get_user(update.effective_user.id)
    summary = store.user_task_summary(update.effective_user.id)
    rows = store.list_tasks(limit=200)
    mine = [t for t in rows if t["user_id"] == update.effective_user.id][:10]
    withdrawals = store.list_withdrawals(user_id=update.effective_user.id, limit=5)

    status_key = {
        "pending": "status_pending",
        "accepted": "status_accepted",
        "rejected": "status_rejected",
    }
    lines = []
    for task in mine:
        label = _text(update, status_key.get(task["status"], "status_pending"))
        line = f"{task['id'][:8]} — {label} — {task['kind']}"
        if task["status"] == "rejected" and task["reviewer_note"]:
            line += f" — {task['reviewer_note']}"
        lines.append(line)

    wd_key = {
        "requested": "wd_requested",
        "paid": "wd_paid",
        "rejected": "wd_rejected",
    }
    wd_lines = [
        f"#{w['id']} — {w['amount_cents'] / 100:.2f}$ — {_text(update, wd_key.get(w['status'], 'wd_requested'))}"
        for w in withdrawals
    ]

    keyboard_buttons = [
        [
            InlineKeyboardButton(
                f"إعادة المراجعة / Recheck {t['id'][:8]}",
                callback_data=f"recheck:{t['id']}",
            )
        ]
        for t in mine
        if t["status"] == "rejected"
    ]
    keyboard_buttons.append([InlineKeyboardButton("القائمة / Menu", callback_data="back_menu")])

    body = (
        (f"الرصيد / Balance: {user['balance_cents'] / 100:.2f}$\n" if user else "")
        + _text(update, "account_summary", a=summary["accepted"], r=summary["rejected"], p=summary["pending"])
        + "\n\n"
        + _text(update, "account_tasks")
        + "\n"
        + ("\n".join(lines) if lines else _text(update, "account_no_tasks"))
        + "\n\n"
        + _text(update, "account_withdrawals")
        + "\n"
        + ("\n".join(wd_lines) if wd_lines else _text(update, "account_no_withdrawals"))
    )
    await target.reply_text(body, reply_markup=InlineKeyboardMarkup(keyboard_buttons))
    return MENU


async def recheck(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    task_id = query.data.split(":", 1)[1]
    task = store.get_task(task_id)
    if not task or task["user_id"] != update.effective_user.id or task["status"] != "rejected":
        await query.edit_message_text("لا يمكن إعادة مراجعة هذه المهمة.")
        return MENU
    store.reopen_task(task_id)
    await query.edit_message_text(_text(update, "reopened"), reply_markup=_menu_keyboard())
    return MENU


async def back_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(_text(update, "menu"), reply_markup=_menu_keyboard())
    return MENU


async def do_withdraw(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    user = store.get_user(update.effective_user.id)
    if user and user["banned"]:
        await query.edit_message_text(_text(update, "banned"))
        return ConversationHandler.END
    await query.edit_message_text(_text(update, "withdraw_hint"))
    return AWAIT_WITHDRAW


async def withdraw_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = store.get_user(update.effective_user.id)
    if not user or not user["consent_at"]:
        await update.message.reply_text(_text(update, "no_wallet"))
        return ConversationHandler.END
    if context.args and context.args[0].lstrip("-").isdigit():
        context.user_data["withdraw_amount"] = int(context.args[0])
        return await save_withdraw(update, context)
    await update.message.reply_text(_text(update, "withdraw_hint"))
    return AWAIT_WITHDRAW


async def save_withdraw(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    raw = (update.message.text or "").strip()
    amount = context.user_data.pop("withdraw_amount", None)
    if amount is None:
        if not raw.lstrip("-").isdigit():
            await update.message.reply_text(_text(update, "withdraw_hint"))
            return AWAIT_WITHDRAW
        amount = int(raw)
    user = store.get_user(update.effective_user.id)
    if user and user["banned"]:
        await update.message.reply_text(_text(update, "banned"))
        return ConversationHandler.END
    if not user or not user["wallet_address"]:
        await update.message.reply_text(_text(update, "no_wallet"))
        return MENU
    if amount < MIN_WITHDRAWAL_CENTS:
        await update.message.reply_text(
            _text(update, "min_withdraw", amount=f"{MIN_WITHDRAWAL_CENTS / 100:.2f}")
        )
        return MENU
    if amount > user["balance_cents"]:
        await update.message.reply_text(_text(update, "no_balance"))
        return MENU
    store.create_withdrawal(
        user["telegram_id"], amount, user["wallet_type"] or "", user["wallet_address"] or ""
    )
    await update.message.reply_text(_text(update, "withdraw_done"), reply_markup=_menu_keyboard())
    return MENU


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text(_text(update, "cancel"))
    return ConversationHandler.END


# ---- أوامر المالك والوارد العام --------------------------------------------

async def myid(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(f"معرّف محادثتك: {update.effective_chat.id}")


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_owner(update):
        return
    await update.message.reply_text(
        "/myid — عرض معرّفك\n"
        "/inbox — آخر الرسائل\n"
        "/reply <رمز> <نص> — رد على رسالة\n"
        "/mark <رمز> — تحديدها كمعالجة\n"
        "/save <رمز> — حفظ مرفقها محلياً\n"
        "/forward <رمز> — تحويلها\n"
        "/delete <رمز> — حذفها\n"
        "/status — حالة النظام"
    )


async def inbox(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_owner(update):
        return
    items = store.list_messages(limit=10)
    if not items:
        await update.message.reply_text("صندوق الوارد فارغ.")
        return
    lines = [f"{item['id'][:8]} [{item['source']}] {item['text'][:60] or 'مرفق'}" for item in items]
    await update.message.reply_text("\n".join(lines))


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_owner(update):
        return
    data = store.stats()
    await update.message.reply_text(
        f"الرسائل: {data['total']} | جديدة: {data['new']} | أوامر معلّقة: {data['pending_commands']} "
        f"| مستخدمون: {data['users']} | مهام معلّقة: {data['pending_tasks']}"
    )


def _resolve(context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        return None
    return store.find_message(context.args[0])


async def reply_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_owner(update):
        return
    message = _resolve(context)
    if not message or len(context.args) < 2:
        await update.message.reply_text("الصيغة: /reply <رمز> <النص>")
        return
    text = " ".join(context.args[1:])
    store.add_command(message["id"], message["source"], "reply", {"text": text})
    await update.message.reply_text("أُضيف الرد إلى قائمة التنفيذ.")


def simple_command(action: str):
    """يبني معالج أمر للمالك. دالة عادية (لا async) حتى لا يُمرَّر كائن coroutine كـ callback."""

    async def handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not await require_owner(update):
            return
        message = _resolve(context)
        if not message:
            await update.message.reply_text("الرمز غير موجود أو غير فريد.")
            return
        store.add_command(message["id"], message["source"], action)
        await update.message.reply_text(f"أُضيف الأمر {action} إلى قائمة التنفيذ.")
    return handler


async def process_commands(context: ContextTypes.DEFAULT_TYPE) -> None:
    for command in store.pending_commands("bot"):
        message = store.get_message(command["message_id"]) if command["message_id"] else None
        payload = json.loads(command["payload"] or "{}")
        action = command["action"]
        try:
            if action == "notify":
                user = store.get_user(int(payload["user_id"]))
                if not user:
                    raise ValueError("المستخدم غير موجود")
                await context.bot.send_message(
                    chat_id=user["telegram_id"], text=payload["text"]
                )
            elif action in {"notify_accepted", "notify_rejected"}:
                user = store.get_user(int(payload["user_id"]))
                if not user:
                    raise ValueError("المستخدم غير موجود")
                key = "accepted" if action == "notify_accepted" else "rejected"
                amount = f"{payload.get('amount_cents', 0) / 100:.2f}"
                await context.bot.send_message(
                    chat_id=user["telegram_id"],
                    text=T[user["language"]][key].format(amount=amount),
                )
            elif action == "recheck_notify":
                user = store.get_user(int(payload["user_id"]))
                if not user:
                    raise ValueError("المستخدم غير موجود")
                await context.bot.send_message(
                    chat_id=user["telegram_id"], text=T[user["language"]]["reopened"]
                )
            elif not message:
                raise ValueError("الرسالة غير موجودة")
            elif action == "reply":
                await context.bot.send_message(
                    chat_id=int(message["chat_id"]),
                    text=payload["text"],
                    reply_to_message_id=int(message["message_ref"]),
                )
            elif action == "save":
                if not message["media_file_id"]:
                    raise ValueError("لا يوجد مرفق لهذه الرسالة")
                telegram_file = await context.bot.get_file(message["media_file_id"])
                suffix = Path(telegram_file.file_path or "").suffix
                target = store.MEDIA_DIR / f"{message['id'][:8]}_{command['id']}{suffix}"
                await telegram_file.download_to_drive(target)
                store.set_media_path(message["id"], str(target))
            elif action == "forward":
                if not FORWARD_CHAT_ID:
                    raise ValueError("FORWARD_CHAT_ID غير مضبوط في .env")
                await context.bot.forward_message(
                    chat_id=int(FORWARD_CHAT_ID),
                    from_chat_id=int(message["chat_id"]),
                    message_id=int(message["message_ref"]),
                )
            elif action == "delete":
                await context.bot.delete_message(
                    chat_id=int(message["chat_id"]),
                    message_id=int(message["message_ref"]),
                )
            elif action == "mark":
                store.set_message_status(message["id"], "done")
            else:
                raise ValueError(f"إجراء غير معروف: {action}")
            store.finish_command(command["id"], True, "تم")
        except Exception as exc:
            log.warning("فشل الأمر %s: %s", command["id"], exc)
            store.finish_command(command["id"], False, str(exc))


def build_application():
    application = ApplicationBuilder().token(BOT_TOKEN).build()

    conversation = ConversationHandler(
        # allow_reentry=True يجعل نقاط الدخول تُفحص أولاً، فتعمل أوامر المستخدم
        # (/balance /account /withdraw) حتى لو لم تبدأ محادثة سابقة.
        entry_points=[
            CommandHandler("start", start),
            CommandHandler("menu", menu),
            CommandHandler("balance", show_balance),
            CommandHandler("account", my_account),
            CommandHandler("withdraw", withdraw_command),
            CommandHandler("cancel", cancel),
        ],
        states={
            LANGUAGE: [
                CallbackQueryHandler(begin, pattern="^begin$"),
                CallbackQueryHandler(set_language, pattern="^lang:"),
            ],
            WALLET: [CallbackQueryHandler(choose_wallet, pattern="^wallet:")],
            WALLET_ADDRESS: [MessageHandler(filters.TEXT & ~filters.COMMAND, save_wallet_address)],
            TERMS: [CallbackQueryHandler(agree, pattern="^agree$")],
            MENU: [
                CallbackQueryHandler(do_upload, pattern="^do_upload$"),
                CallbackQueryHandler(do_caption, pattern="^do_caption$"),
                CallbackQueryHandler(show_balance, pattern="^balance$"),
                CallbackQueryHandler(my_account, pattern="^my_account$"),
                CallbackQueryHandler(recheck, pattern="^recheck:"),
                CallbackQueryHandler(back_menu, pattern="^back_menu$"),
                CallbackQueryHandler(do_withdraw, pattern="^do_withdraw$"),
                MessageHandler(filters.PHOTO, on_photo_upload),
            ],
            AWAIT_CAPTION: [MessageHandler(filters.TEXT & ~filters.COMMAND, save_caption)],
            AWAIT_WITHDRAW: [MessageHandler(filters.TEXT & ~filters.COMMAND, save_withdraw)],
        },
        fallbacks=[],
        allow_reentry=True,
    )
    application.add_handler(conversation)
    application.add_handler(CommandHandler("myid", myid))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("inbox", inbox))
    application.add_handler(CommandHandler("status", status))
    application.add_handler(CommandHandler("reply", reply_command))
    application.add_handler(CommandHandler("mark", simple_command("mark")))
    application.add_handler(CommandHandler("save", simple_command("save")))
    application.add_handler(CommandHandler("forward", simple_command("forward")))
    application.add_handler(CommandHandler("delete", simple_command("delete")))
    application.job_queue.run_repeating(process_commands, interval=2, first=1)
    return application


def main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("أضف BOT_TOKEN إلى ملف .env أولاً.")
    build_application().run_polling()


if __name__ == "__main__":
    main()
