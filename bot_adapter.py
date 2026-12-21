"""مكيّف بوت BotFather: تسجيل متدرّج، مهام، مراجعة، سحب، وأوامر تحكم للمالك.

الواجهة مبنية في `ui.py` والنصوص في `i18n.py`، وكل مرحلة من مراحل التسجيل
تستبدل التي قبلها (تحرير الرسالة نفسها) مع زر رجوع فعّال.
"""

import asyncio
import json
import logging
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest, NetworkError, TimedOut
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    ExtBot,
    MessageHandler,
    filters,
)
from telegram.request import HTTPXRequest

from config import (
    BOT_TOKEN,
    FORWARD_CHAT_ID,
    MIN_WITHDRAWAL_CENTS,
    OWNER_IDS,
    REFERRALS_PER_REWARD,
)
from i18n import T, lang_of, tr
import store
import ui
import wallets

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s", level=logging.INFO
)
# تمنع تسجيل عناوين طلبات Telegram التي تحتوي التوكن في السجلات.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
log = logging.getLogger("bot")

# حالات المحادثة
(
    START,
    LANGUAGE,
    WALLET,
    WALLET_ADDRESS,
    TERMS,
    MENU,
    AWAIT_CAPTION,
    AWAIT_WITHDRAW,
    CHANGE_WALLET,
    CHANGE_ADDRESS,
) = range(10)

# مهلات أوسع: الشبكة قد تتذبذب، والتحديث الذي يضيع لا يُستعاد.
CONNECT_TIMEOUT = 30
READ_TIMEOUT = 30
WRITE_TIMEOUT = 30
POOL_TIMEOUT = 30


class ResilientBot(ExtBot):
    """يعيد إرسال الطلب عند انقطاع الشبكة حتى لا يضيع تفاعل المستخدم."""

    MAX_ATTEMPTS = 3
    BACKOFF_SECONDS = (2, 5)

    async def _do_post(self, endpoint, data, **kwargs):
        for attempt in range(self.MAX_ATTEMPTS):
            try:
                return await super()._do_post(endpoint=endpoint, data=data, **kwargs)
            except (TimedOut, NetworkError) as error:
                if attempt == self.MAX_ATTEMPTS - 1:
                    raise
                delay = self.BACKOFF_SECONDS[min(attempt, len(self.BACKOFF_SECONDS) - 1)]
                log.warning(
                    "انقطاع شبكة على %s — إعادة المحاولة بعد %ss (%s)", endpoint, delay, error
                )
                await asyncio.sleep(delay)


def user_lang(update: Update) -> str:
    """لغة المستخدم كما هي محفوظة في قاعدة البيانات."""
    user = store.get_user(update.effective_user.id)
    return lang_of(user["language"] if user else None)


def _text(update: Update, key: str, **kwargs) -> str:
    return tr(user_lang(update), key, **kwargs)


def _menu_screen(update: Update) -> tuple[str, InlineKeyboardMarkup]:
    return ui.menu_screen(user_lang(update))


def _balance_screen(update: Update, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
    user = store.get_user(update.effective_user.id)
    summary = store.user_task_summary(update.effective_user.id)
    return ui.balance_screen(
        user_lang(update),
        balance_cents=user["balance_cents"] if user else 0,
        accepted=summary["accepted"],
        rejected=summary["rejected"],
        pending=summary["pending"],
        referrals=user["referral_count"] if user else 0,
        referrals_needed=REFERRALS_PER_REWARD,
        wallet=(user["wallet_type"] or "—") if user else "—",
        link=context_link(update, context),
    )


def context_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    """رابط الإحالة (يُبنى بلا سياق طلب)."""
    return f"https://t.me/{context_username(context)}?start={update.effective_user.id}"


def context_username(context: ContextTypes.DEFAULT_TYPE) -> str:
    """اسم البوت كماعرفه تليجرام."""
    return getattr(context.bot, "username", "") or ""


def _account_screen(update: Update) -> tuple[str, InlineKeyboardMarkup]:
    user = store.get_user(update.effective_user.id)
    summary = store.user_task_summary(update.effective_user.id)
    rows = store.list_tasks(limit=200)
    tasks = [task for task in rows if task["user_id"] == update.effective_user.id][:10]
    withdrawals = store.list_withdrawals(user_id=update.effective_user.id, limit=5)
    return ui.account_screen(
        user_lang(update),
        balance_cents=user["balance_cents"] if user else 0,
        accepted=summary["accepted"],
        rejected=summary["rejected"],
        pending=summary["pending"],
        tasks=tasks,
        withdrawals=withdrawals,
        wallet=(user["wallet_type"] or "—") if user else "—",
    )


def _withdraw_screen(update: Update) -> tuple[str, InlineKeyboardMarkup]:
    user = store.get_user(update.effective_user.id)
    return ui.withdraw_screen(
        user_lang(update),
        balance_cents=user["balance_cents"] if user else 0,
        minimum_cents=MIN_WITHDRAWAL_CENTS,
    )


async def render(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    screen: tuple[str, InlineKeyboardMarkup],
    scope: str = "menu",
) -> None:
    """يعرض شاشة.

    `scope="wizard"`: يحرّر رسالة المعالج نفسها فيختفي ما قبلها.
    `scope="menu"`: يحرّر الرسالة التي تحمل الزر المضغوط (شاشات القائمة).
    """
    text, keyboard = screen
    query = update.callback_query

    if scope == "wizard":
        wizard_id = context.user_data.get("wizard_message_id")
        if wizard_id:
            try:
                await context.bot.edit_message_text(
                    chat_id=update.effective_chat.id,
                    message_id=wizard_id,
                    text=text,
                    reply_markup=keyboard,
                )
                if query is not None:
                    await query.answer()
                return
            except BadRequest:
                pass

    if query is not None:
        try:
            await query.edit_message_text(text, reply_markup=keyboard)
        except BadRequest:
            message = query.message
            if message is not None and getattr(message, "caption", None) is not None:
                try:
                    await query.edit_message_caption(text, reply_markup=keyboard)
                except BadRequest:
                    sent = await message.reply_text(text, reply_markup=keyboard)
                    return sent.message_id
            else:
                sent = await message.reply_text(text, reply_markup=keyboard)
                return sent.message_id
        finally:
            await query.answer()
        return None
    sent = await update.message.reply_text(text, reply_markup=keyboard)
    return sent.message_id


async def render_wizard(
    update: Update, context: ContextTypes.DEFAULT_TYPE, screen: tuple[str, InlineKeyboardMarkup]
) -> None:
    """يرسم شاشة المعالج على الرسالة نفسها ويثبّت معرّفها."""
    text, keyboard = screen
    wizard_id = context.user_data.get("wizard_message_id")
    if wizard_id:
        try:
            await context.bot.edit_message_text(
                chat_id=update.effective_chat.id,
                message_id=wizard_id,
                text=text,
                reply_markup=keyboard,
            )
            if update.callback_query is not None:
                await update.callback_query.answer()
            return
        except BadRequest:
            pass
    if update.message is None:
        # تحديث بزر بلا رسالة معالج معروفة: نحرّر الرسالة التي تحمل الزر.
        await render(update, context, screen)
        return
    sent = await update.message.reply_text(text, reply_markup=keyboard)
    context.user_data["wizard_message_id"] = sent.message_id


# ---- التسجيل --------------------------------------------------------------


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    referred_by = None
    if context.args and context.args[0].lstrip("-").isdigit():
        candidate = int(context.args[0])
        if candidate != user.id and store.get_user(candidate):
            referred_by = candidate
    store.register_user(user.id, user.username, referred_by)
    current = store.get_user(user.id)
    lang = lang_of(current["language"] if current else None)
    if current and current["banned"]:
        await update.message.reply_text(tr(lang, "banned"))
        return ConversationHandler.END
    if current and current["consent_at"]:
        sent_id = await render(update, context, _menu_screen(update))
        if sent_id:
            context.user_data["wizard_message_id"] = sent_id
        return MENU
    text, keyboard = ui.start_screen(lang)
    sent = await update.message.reply_text(text, reply_markup=keyboard)
    context.user_data["wizard_message_id"] = sent.message_id
    return START


async def begin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """زر «موافق وابدأ»: يُسجّل الموافقة على استخدام الصور ثم يفتح شاشة اللغة."""
    store.register_user(update.effective_user.id, update.effective_user.username)
    store.set_image_consent(update.effective_user.id)
    await render_wizard(update, context, ui.language_screen(user_lang(update)))
    return LANGUAGE


async def set_language(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """اختيار اللغة → شاشة المحفظة."""
    language = update.callback_query.data.split(":", 1)[1]
    store.register_user(update.effective_user.id, update.effective_user.username)
    store.set_language(update.effective_user.id, language)
    await render_wizard(update, context, ui.wallet_screen(language))
    return WALLET


async def choose_wallet(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """اختيار المحفظة → شاشة العنوان."""
    wallet = update.callback_query.data.split(":", 1)[1]
    if wallet not in {key for key, _, _ in ui.WALLETS}:
        return WALLET
    context.user_data["wallet_type"] = wallet
    await render_wizard(
        update, context, ui.address_screen(user_lang(update), wallet_type=wallet)
    )
    return WALLET_ADDRESS


async def save_wallet_address(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """كتابة العنوان: يُتحقق من صحته قبل الحفظ، ويُعاد الطلب إن كان خاطئاً."""
    address = (update.message.text or "").strip()
    wallet_type = context.user_data.get("wallet_type", "")
    address = wallets.normalize(wallet_type, address)
    state = CHANGE_ADDRESS if context.user_data.get("change_wallet") else WALLET_ADDRESS
    reason = wallets.validate(wallet_type, address)
    if reason:
        await update.message.reply_text(
            _text(update, "address_invalid", reason=_text(update, f"address_reason_{reason}"))
        )
        return state
    store.set_wallet(update.effective_user.id, wallet_type, address)
    if context.user_data.pop("change_wallet", False):
        await update.message.reply_text(_text(update, "wallet_changed"))
        await render(update, context, _account_screen(update))
        return MENU
    await render_wizard(update, context, ui.terms_screen(user_lang(update)))
    return TERMS


async def agree(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """قبول الشروط → القائمة الرئيسية."""
    store.complete_onboarding(update.effective_user.id)
    await render_wizard(update, context, _menu_screen(update))
    return MENU


async def go_back(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """زر الرجوع: يعود إلى الشاشة المطلوبة ويعيد رسمها."""
    target = update.callback_query.data.split(":", 1)[1]
    screens = {
        "language": (LANGUAGE, lambda: ui.language_screen(user_lang(update))),
        "wallet": (WALLET, lambda: ui.wallet_screen(user_lang(update))),
        "address": (WALLET_ADDRESS, lambda: ui.address_screen(user_lang(update))),
        "terms": (TERMS, lambda: ui.terms_screen(user_lang(update))),
        "menu": (MENU, lambda: _menu_screen(update)),
        "account": (MENU, lambda: _account_screen(update)),
        "help": (MENU, lambda: ui.help_screen(user_lang(update))),
    }
    if target not in screens:
        await update.callback_query.answer()
        return ConversationHandler.END
    state, builder = screens[target]
    if target == "menu":
        await render(update, context, builder())
    else:
        await render_wizard(update, context, builder())
    return state


async def cancel_flow(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """إلغاء: المسجَّل يعود للقائمة، وغير المسجَّل يرى شاشة الإلغاء."""
    user = store.get_user(update.effective_user.id)
    if user and user["consent_at"]:
        await return_to_menu(update, context)
        return MENU
    await render_wizard(update, context, ui.cancelled_screen(user_lang(update)))
    return START


async def return_to_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """يعيد المستخدم إلى القائمة الرئيسية (كل شاشة فرعية تنتهي هنا)."""
    scope = "wizard" if context.user_data.get("wizard_message_id") else "menu"
    await render(update, context, _menu_screen(update), scope=scope)


# ---- القائمة والYgentry subsidiary ----------------------------------------


async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = store.get_user(update.effective_user.id)
    if not user or not user["consent_at"]:
        await update.message.reply_text(_text(update, "no_wallet"))
        return ConversationHandler.END
    await render(update, context, _menu_screen(update))
    return MENU


async def open_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """زر «القائمة» في الشاشات الفرعية."""
    await render(update, context, _menu_screen(update))
    return MENU


async def act_upload(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await render(update, context, ui.upload_screen(user_lang(update)))
    return MENU


async def act_caption(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    images = store.list_stock(active_only=True)
    if not images:
        await return_to_menu(update, context)
        await update.callback_query.message.reply_text(_text(update, "no_stock"))
        return MENU
    image = images[0]
    context.user_data["caption_stock_id"] = image["id"]
    with open(image["file_path"], "rb") as photo:
        await update.callback_query.message.reply_photo(
            photo=photo,
            caption=tr(user_lang(update), "caption_body"),
            reply_markup=InlineKeyboardMarkup([[ui.menu_button(user_lang(update))]]),
        )
    return AWAIT_CAPTION


async def act_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await render(update, context, ui.help_screen(user_lang(update)))
    return MENU


async def act_change_wallet(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """من «حسابي»: تغيير المحفظة."""
    context.user_data["change_wallet"] = True
    await render(update, context, ui.wallet_change_screen(user_lang(update)))
    return CHANGE_WALLET


async def choose_wallet_change(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """اختيار المحفظة الجديدة → شاشة العنوان."""
    wallet = update.callback_query.data.split(":", 1)[1]
    if wallet not in {key for key, _, _ in ui.WALLETS}:
        return CHANGE_WALLET
    context.user_data["wallet_type"] = wallet
    await render(
        update,
        context,
        ui.address_screen(user_lang(update), back_to="account", wallet_type=wallet),
    )
    return CHANGE_ADDRESS


async def act_balance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await render(update, context, _balance_screen(update, context))
    return MENU


async def act_account(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await render(update, context, _account_screen(update))
    return MENU


async def act_withdraw(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await render(update, context, _withdraw_screen(update))
    return AWAIT_WITHDRAW


async def share_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """زر «مشاركة رابط الدعوة» يفتح نافذة المشاركة."""
    bot_username = context_username(context)
    link = f"https://t.me/{bot_username}?start={update.effective_user.id}"
    share = f"https://t.me/share/url?url={link}&text={_text(update, 'share_prompt')}"
    await update.callback_query.answer(url=share, cache_time=0)
    return MENU


async def save_caption(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    description = (update.message.text or "").strip()
    stock_id = context.user_data.pop("caption_stock_id", None)
    if not stock_id or not description:
        await update.message.reply_text(_text(update, "caption_body"))
        return AWAIT_CAPTION
    store.create_task(
        user_id=update.effective_user.id,
        kind="caption",
        stock_id=stock_id,
        description=description,
    )
    await update.message.reply_text(_text(update, "submitted"))
    await return_to_menu(update, context)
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
    await return_to_menu(update, context)


async def recheck(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """طلب إعادة مراجعة مهمة مرفوضة."""
    task_id = update.callback_query.data.split(":", 1)[1]
    task = store.get_task(task_id)
    if not task or task["user_id"] != update.effective_user.id or task["status"] != "rejected":
        await update.callback_query.answer()
        return MENU
    store.reopen_task(task_id)
    await render(update, context, _account_screen(update))
    await update.callback_query.message.reply_text(
        _text(update, "task_reopened_note", id=task_id[:8])
    )
    return MENU


async def withdraw_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = store.get_user(update.effective_user.id)
    if not user or not user["consent_at"]:
        await update.message.reply_text(_text(update, "no_wallet"))
        return ConversationHandler.END
    if context.args and context.args[0].lstrip("-").isdigit():
        context.user_data["withdraw_amount"] = int(context.args[0])
        return await save_withdraw(update, context)
    await render(update, context, _withdraw_screen(update))
    return AWAIT_WITHDRAW


async def save_withdraw(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    raw = (update.message.text or "").strip()
    amount = context.user_data.pop("withdraw_amount", None)
    if amount is None:
        if not raw.lstrip("-").isdigit():
            await update.message.reply_text(_text(update, "invalid_number"))
            return AWAIT_WITHDRAW
        amount = int(raw)
    user = store.get_user(update.effective_user.id)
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
    await update.message.reply_text(_text(update, "withdraw_done"))
    await return_to_menu(update, context)
    return MENU


# ---- أوامر المالك والوارد العام --------------------------------------------


def is_owner(update: Update) -> bool:
    user = update.effective_user
    return bool(user and user.id in OWNER_IDS)


async def require_owner(update: Update) -> bool:
    if is_owner(update):
        return True
    await update.message.reply_text("هذا الأمر مخصص للمالك فقط.")
    return False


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


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """يسجّل أي فشل بدل ابتلاعه بصمت."""
    log.error("فشل معالجة تحديث: %s", context.error, exc_info=context.error)


def build_application():
    request = HTTPXRequest(
        connect_timeout=CONNECT_TIMEOUT,
        read_timeout=READ_TIMEOUT,
        write_timeout=WRITE_TIMEOUT,
        pool_timeout=POOL_TIMEOUT,
    )
    get_updates_request = HTTPXRequest(
        connect_timeout=CONNECT_TIMEOUT,
        read_timeout=READ_TIMEOUT + 15,
        write_timeout=WRITE_TIMEOUT,
        pool_timeout=POOL_TIMEOUT,
    )
    bot = ResilientBot(token=BOT_TOKEN, request=request, get_updates_request=get_updates_request)
    application = ApplicationBuilder().bot(bot).build()

    # أزرار مشتركة تعمل في كل الشاشات: الرجوع والإلغاء والعودة للقائمة.
    common_handlers = [
        CallbackQueryHandler(go_back, pattern="^back:"),
        CallbackQueryHandler(cancel_flow, pattern="^cancel$"),
        CallbackQueryHandler(open_menu, pattern="^menu$"),
    ]
    wizard_handlers = common_handlers + [
        CallbackQueryHandler(begin, pattern="^start$"),
        CallbackQueryHandler(set_language, pattern="^lang:"),
        CallbackQueryHandler(choose_wallet, pattern="^wallet:"),
        CallbackQueryHandler(agree, pattern="^agree$"),
    ]
    menu_handlers = common_handlers + [
        CallbackQueryHandler(act_upload, pattern="^act:upload$"),
        CallbackQueryHandler(act_caption, pattern="^act:caption$"),
        CallbackQueryHandler(act_balance, pattern="^act:balance$"),
        CallbackQueryHandler(act_account, pattern="^act:account$"),
        CallbackQueryHandler(act_withdraw, pattern="^act:withdraw$"),
        CallbackQueryHandler(act_help, pattern="^act:help$"),
        CallbackQueryHandler(act_change_wallet, pattern="^act:change_wallet$"),
        CallbackQueryHandler(share_link, pattern="^share$"),
        CallbackQueryHandler(recheck, pattern="^recheck:"),
    ]
    change_handlers = common_handlers + [
        CallbackQueryHandler(choose_wallet_change, pattern="^wallet:"),
    ]

    conversation = ConversationHandler(
        # allow_reentry=True يجعل نقاط الدخول تُفحص أولاً، فتعمل أوامر المستخدم
        # (/balance /account /withdraw) حتى لو لم تبدأ محادثة سابقة.
        entry_points=[
            CommandHandler("start", start),
            CommandHandler("menu", menu),
            CommandHandler("balance", act_balance),
            CommandHandler("account", act_account),
            CommandHandler("withdraw", withdraw_command),
            CommandHandler("cancel", cancel_flow),
        ],
        states={
            START: wizard_handlers,
            LANGUAGE: wizard_handlers,
            WALLET: wizard_handlers,
            WALLET_ADDRESS: wizard_handlers
            + [MessageHandler(filters.TEXT & ~filters.COMMAND, save_wallet_address)],
            TERMS: wizard_handlers,
            MENU: menu_handlers + [MessageHandler(filters.PHOTO, on_photo_upload)],
            AWAIT_CAPTION: common_handlers
            + [MessageHandler(filters.TEXT & ~filters.COMMAND, save_caption)],
            AWAIT_WITHDRAW: common_handlers
            + [MessageHandler(filters.TEXT & ~filters.COMMAND, save_withdraw)],
            CHANGE_WALLET: change_handlers,
            CHANGE_ADDRESS: common_handlers
            + [MessageHandler(filters.TEXT & ~filters.COMMAND, save_wallet_address)],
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
    application.add_error_handler(on_error)
    application.job_queue.run_repeating(process_commands, interval=2, first=1)
    return application


def main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("أضف BOT_TOKEN إلى .env أولاً.")
    build_application().run_polling()


if __name__ == "__main__":
    main()
