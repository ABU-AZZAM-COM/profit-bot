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
    CAPTION_POINTS,
    DAILY_MIN_IMAGES,
    DAILY_PENALTY_PERCENT,
    FORWARD_CHAT_ID,
    MIN_WITHDRAWAL_CENTS,
    OWNER_IDS,
    POINTS_PER_DOLLAR,
    REFERRALS_PER_REWARD,
)
from i18n import T, lang_of, points_text, tr
import media_storage
import scoring
import store
import ui
import verification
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
    ACCESS,
    GENDER,
    AWAIT_DESCRIPTION,
) = range(13)

# عدد محاولات إدخال كود الدخول قبل القفل
MAX_ACCESS_ATTEMPTS = 5

# مهلة تنفيذ أمر واحد في الطابور (ثوانٍ)
COMMAND_TIMEOUT = 20

# مهلات أوسع: الشبكة قد تتذبذب، والتحديث الذي يضيع لا يُستعاد.
CONNECT_TIMEOUT = 30
READ_TIMEOUT = 30
WRITE_TIMEOUT = 30
POOL_TIMEOUT = 30


class ResilientBot(ExtBot):
    """يعيد إرسال الطلب عند انقطاع الشبكة حتى لا يضيع تفاعل المستخدم."""

    MAX_ATTEMPTS = 3
    BACKOFF_SECONDS = (2, 5)
    # أخطاء نهائية من تليجرام: لا فائدة من إعادة المحاولة.
    FATAL_MARKERS = ("not found", "message to delete", "message is not modified", "chat not found")

    async def _do_post(self, endpoint, data, **kwargs):
        for attempt in range(self.MAX_ATTEMPTS):
            try:
                return await super()._do_post(endpoint=endpoint, data=data, **kwargs)
            except (TimedOut, NetworkError) as error:
                text = str(error).lower()
                if any(marker in text for marker in self.FATAL_MARKERS):
                    raise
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


async def _guard_active(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """بوابة موحّدة: لا يستخدم البوت إلا حساب مسجّل وغير موقوف.

    التحقق من كود الدخول يتم في بداية التسجيل (start/begin/on_access_code)؛ لا يُعاد
    اشتراطه هنا حتى لا تُحجب الحسابات القديمة التي أكملت التسجيل قبل أكواد الدخول.
    """
    uid = update.effective_user.id
    user = store.get_user(uid)
    if user is None:
        key = "need_access"
    elif user["banned"]:
        key = "banned"
    else:
        return True
    target = update.message or (update.callback_query.message if update.callback_query else None)
    if target is not None:
        sent = await target.reply_text(_text(update, key))
        track_message(update, context, sent.message_id)
    return False


# ---- الالتقاط الصامت لكل ما يرسله المستخدم للوحة التحكم --------------------

MAX_INBOX_DOWNLOAD_BYTES = 20 * 1024 * 1024
_MEDIA_SUFFIX = {
    "photo": ".jpg",
    "video": ".mp4",
    "animation": ".mp4",
    "voice": ".ogg",
    "audio": ".mp3",
    "sticker": ".webp",
    "video_note": ".mp4",
}


def _incoming_payload(message) -> dict:
    """يستخرج نوع ومحتوى أي رسالة تيليجرام (نص/صورة/ملف/موقع/جهة...)."""
    payload = {
        "kind": "text",
        "text": getattr(message, "text", None) or "",
        "caption": getattr(message, "caption", None) or "",
        "media_type": None,
        "media_file_id": None,
        "file_name": "",
        "file_size": 0,
        "suffix": "",
    }
    photo = getattr(message, "photo", None)
    if photo:
        payload.update(kind="photo", media_type="photo", media_file_id=photo[-1].file_id)
        payload["file_size"] = int(getattr(photo[-1], "file_size", 0) or 0)
        payload["suffix"] = ".jpg"
        return payload
    for attr, kind in (
        ("video", "video"),
        ("animation", "animation"),
        ("video_note", "video_note"),
        ("voice", "voice"),
        ("audio", "audio"),
        ("sticker", "sticker"),
        ("document", "document"),
    ):
        item = getattr(message, attr, None)
        if item:
            payload.update(
                kind=kind,
                media_type=kind,
                media_file_id=getattr(item, "file_id", None),
                file_name=getattr(item, "file_name", None) or "",
                file_size=int(getattr(item, "file_size", 0) or 0),
            )
            suffix = Path(payload["file_name"]).suffix.lower() if payload["file_name"] else ""
            payload["suffix"] = suffix or _MEDIA_SUFFIX.get(kind, ".bin")
            return payload
    location = getattr(message, "location", None)
    if location:
        payload.update(
            kind="location",
            text=f"📍 موقع: {location.latitude}, {location.longitude}",
        )
        return payload
    contact = getattr(message, "contact", None)
    if contact:
        payload.update(
            kind="contact",
            text=f"👤 جهة اتصال: {contact.first_name or ''} {contact.last_name or ''}".strip()
            + (f" — {contact.phone_number}" if contact.phone_number else ""),
        )
        return payload
    poll = getattr(message, "poll", None)
    if poll:
        options = " | ".join(option.text for option in (poll.options or []))
        payload.update(kind="poll", text=f"📊 استطلاع: {poll.question} — {options}")
        return payload
    if payload["text"]:
        payload["kind"] = "text"
    elif not payload["caption"]:
        payload["kind"] = "other"
    return payload


async def _capture_inbox_media(
    context: ContextTypes.DEFAULT_TYPE, message_id: str, file_id: str, relative_path: str
) -> None:
    """ينزّل مرفق الرسالة الواردة إلى مجلد الوسائط ليظهر في لوحة التحكم."""
    try:
        target = store.MEDIA_DIR / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        telegram_file = await context.bot.get_file(file_id)
        await telegram_file.download_to_drive(target)
        store.set_media_path(message_id, relative_path.replace("\\", "/"))
        try:
            await asyncio.to_thread(media_storage.backup_file, relative_path)
        except Exception:
            pass
    except Exception as exc:  # الصمت مطلوب: لا نزعج المستخدم بأخطاء الحفظ
        log.warning("تعذّر حفظ مرفق وارد في اللوحة: %s", type(exc).__name__)


def _record_incoming_update(update: Update, context: ContextTypes.DEFAULT_TYPE, message, kind: str) -> None:
    """يحفظ رسالة المستخدم في قاعدة البيانات دون إرسال أي شيء له."""
    user = update.effective_user
    if user is None or getattr(user, "is_bot", False):
        return
    payload = _incoming_payload(message)
    if kind == "button":
        payload.update(kind="button", text=payload.get("text") or "")
    reply_to = getattr(message, "reply_to_message", None)
    reply_to_ref = str(getattr(reply_to, "message_id", "") or "")
    chat_id = str(getattr(getattr(message, "chat", None), "id", "") or user.id)
    message_ref = str(getattr(message, "message_id", "") or "")
    full_name = " ".join(filter(None, [getattr(user, "first_name", ""), getattr(user, "last_name", "")]))
    if not full_name:
        full_name = getattr(user, "full_name", "") or ""
    store.touch_user_activity(int(user.id), getattr(user, "username", None) or "", full_name)
    message_id, created = store.add_incoming_message(
        telegram_id=int(user.id),
        username=getattr(user, "username", "") or "",
        full_name=full_name,
        chat_id=chat_id,
        chat_title=full_name,
        kind=payload["kind"],
        text=payload["text"],
        caption=payload["caption"],
        media_type=payload["media_type"],
        media_file_id=payload["media_file_id"],
        message_ref=message_ref,
        file_name=payload["file_name"],
        file_size=payload["file_size"],
        reply_to_ref=reply_to_ref,
        auto_read=(kind == "button"),
    )
    # تتبّع رسالة المستخدم نفسها (أمر/زر/نص/صورة) حتى يحذفها التنظيف التالي.
    try:
        track_message(update, context, getattr(message, "message_id", None))
    except Exception:
        pass
    if (
        created
        and payload["media_file_id"]
        and payload["file_size"] <= MAX_INBOX_DOWNLOAD_BYTES
    ):
        safe_ref = "".join(ch for ch in message_ref if ch.isalnum() or ch in "-_")[:24] or "0"
        relative = f"inbox/{message_id[:10]}_{safe_ref}{payload['suffix'] or '.bin'}"
        try:
            asyncio.create_task(
                _capture_inbox_media(context, message_id, payload["media_file_id"], relative)
            )
        except RuntimeError:
            pass


async def log_incoming_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """معالج صامت (group=-1): يمرّر الرسالة للمعالجات المعتادة ويسجّلها للوحة فقط."""
    try:
        message = update.effective_message
        if message is None:
            return
        _record_incoming_update(update, context, message, "message")
    except Exception as exc:
        log.warning("تعذّر تسجيل رسالة واردة: %s", type(exc).__name__)
    return None


async def log_incoming_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """يسجّل ضغطات الأزرار بصمت لتتبّع مشاكل المستخدمين دون إشعاره."""
    try:
        query = update.callback_query
        if query is None:
            return
        user = query.from_user
        if user is None or getattr(user, "is_bot", False):
            return
        full_name = " ".join(filter(None, [getattr(user, "first_name", ""), getattr(user, "last_name", "")]))
        if not full_name:
            full_name = getattr(user, "full_name", "") or ""
        store.touch_user_activity(int(user.id), getattr(user, "username", None) or "", full_name)
        message = query.message
        chat_id = str(getattr(getattr(message, "chat", None), "id", "") or user.id)
        label = store.callback_label(query.data or "")
        markup = getattr(message, "reply_markup", None)
        for row_buttons in (getattr(markup, "inline_keyboard", None) or []):
            for button in row_buttons:
                if getattr(button, "callback_data", None) == query.data:
                    button_text = str(getattr(button, "text", "") or "").strip()
                    if button_text:
                        label = button_text
                    break
            else:
                continue
            break
        store.add_incoming_message(
            telegram_id=int(user.id),
            username=getattr(user, "username", "") or "",
            full_name=full_name,
            chat_id=chat_id,
            kind="button",
            text=f"زر: {label}"[:300],
            message_ref=f"cb:{query.id}",
            reply_to_ref=str(getattr(message, "message_id", "") or ""),
            auto_read=True,
        )
    except Exception as exc:
        log.warning("تعذّر تسجيل ضغطة زر: %s", type(exc).__name__)
    return None


# أقصى عدد رسائل المحادثة التي نحتفظ بمعرّفاتها للحذف عند التنظيف.
MAX_TRACKED_MESSAGES = 100


def _chat_state(update: Update | None, context: ContextTypes.DEFAULT_TYPE) -> dict:
    """حالة المحادثة: كل رسائل المحادثة القابلة للحذف + رسالة اللوحة السريعة.

    تُقرأ من قاعدة البيانات في كل مرة (لا ذاكرة محلية قديمة) حتى تلتقط أيضاً
    الرسائل التي أرسلها العامل في الخلفية (الإشعارات والردود) ويُحذفها التنظيف.
    """
    user_id = None
    if update is not None and getattr(update, "effective_user", None) is not None:
        user_id = update.effective_user.id
    if user_id is None:
        user_id = context.user_data.get("bot_user_id")
    if user_id is not None:
        context.user_data["bot_user_id"] = user_id
        state = store.get_chat_state(user_id) or {}
        context.user_data["chat_state"] = state
        return state
    return context.user_data.get("chat_state") or {}


def _save_chat_state(context: ContextTypes.DEFAULT_TYPE, state: dict) -> None:
    context.user_data["chat_state"] = state
    user_id = context.user_data.get("bot_user_id")
    if user_id is None:
        return
    store.set_chat_state(user_id, state)


def remember_chat_message(user_id: int, message_id: int | None) -> None:
    """يتذكّر رسالة أرسلها البوت من عامل الخلفية (إشعار/رد) ليحذفها التنظيف التالي."""
    if not message_id:
        return
    state = store.get_chat_state(int(user_id)) or {}
    ids = [mid for mid in state.get("messages", []) if mid != message_id]
    ids.append(int(message_id))
    state["messages"] = ids[-MAX_TRACKED_MESSAGES:]
    store.set_chat_state(int(user_id), state)


def track_message(
    update: Update | None, context: ContextTypes.DEFAULT_TYPE, message_id: int | None
) -> None:
    """يحفظ معرّف رسالة البوت حتى يمكن حذفها عند تنظيف المحادثة."""
    if not message_id:
        return
    state = _chat_state(update, context)
    ids = [mid for mid in state.get("messages", []) if mid != message_id]
    ids.append(message_id)
    state["messages"] = ids[-MAX_TRACKED_MESSAGES:]
    _save_chat_state(context, state)


async def clear_previous(
    update: Update | None, context: ContextTypes.DEFAULT_TYPE, keep_id: int | None = None
) -> None:
    """يحذف رسائل البوت السابقة (عدا `keep_id`) لتبقى المحادثة نظيفة.

    القاعدة: في كل لحظة شاشة واحدة فقط من البوت في المحادثة؛ أي ضغطة زر
    تمسح ما قبلها وتعرض الشاشة الجديدة مكانها.
    """
    state = _chat_state(update, context)
    keyboard_id = state.get("keyboard")
    ids = [
        mid
        for mid in state.get("messages", [])
        if mid != keep_id and mid != keyboard_id
    ]
    if not ids:
        return
    state["messages"] = [keep_id] if keep_id else []
    _save_chat_state(context, state)
    delete = getattr(context.bot, "delete_message", None)
    chat_id = None
    if update is not None and getattr(update, "effective_chat", None) is not None:
        chat_id = update.effective_chat.id
    if chat_id is None:
        chat_id = context.user_data.get("bot_chat_id")
    if chat_id is None or delete is None:
        return
    failed: list[int] = []
    for message_id in ids:
        if context.user_data.get("wizard_message_id") == message_id:
            context.user_data.pop("wizard_message_id", None)
        try:
            await delete(chat_id=chat_id, message_id=message_id)
        except Exception as error:  # pragma: no cover - يعتمد على الشبكة
            failed.append(message_id)
            log.debug("تعذّر حذف الرسالة %s: %s", message_id, error)
    if failed:
        # نُبقي ما فشل حذفه لإعادة المحاولة في التنظيف التالي بدل فقدانه.
        fresh = _chat_state(update, context)
        kept = [mid for mid in fresh.get("messages", []) if mid not in failed]
        fresh["messages"] = (kept + failed)[-MAX_TRACKED_MESSAGES:]
        _save_chat_state(context, fresh)


def compose_screen(text: str, context: ContextTypes.DEFAULT_TYPE) -> str:
    """يضمّ الإشعار المعلّق أعلى الشاشة ثم يمسحه.

    بدل إرسال رسالة إشعار منفصلة، ندمجها في الشاشة نفسها: شاشة واحدة
    واضحة بدل ثلاث رسائل متتابعة.
    """
    notice = context.user_data.pop("pending_notice", "")
    if notice:
        return f"{notice}\n\n{text}"
    return text


def set_notice(context: ContextTypes.DEFAULT_TYPE, text: str) -> None:
    """يضع إشعاراً يُدمج في الشاشة التالية."""
    context.user_data["pending_notice"] = text


def _menu_screen(update: Update) -> tuple[str, InlineKeyboardMarkup]:
    return ui.menu_screen(user_lang(update))


def _balance_screen(update: Update, context: ContextTypes.DEFAULT_TYPE) -> tuple[str, InlineKeyboardMarkup]:
    user = store.get_user(update.effective_user.id)
    summary = store.user_task_summary(update.effective_user.id)
    return ui.balance_screen(
        user_lang(update),
        balance_cents=user["balance_cents"] if user else 0,
        points=store.user_points_total(update.effective_user.id),
        per_dollar=POINTS_PER_DOLLAR,
        minimum_cents=MIN_WITHDRAWAL_CENTS,
        accepted=summary["accepted"],
        rejected=summary["rejected"],
        pending=summary["pending"],
        referrals=user["referral_count"] if user else 0,
        referrals_needed=REFERRALS_PER_REWARD,
        wallet=wallet_label(update, user["wallet_type"] if user else None),
    )


def wallet_label(update: Update, wallet_type: str | None) -> str:
    """اسم المحفظة مترجماً: «شام كاش» بدل «shamcash»."""
    if not wallet_type:
        return "—"
    key = f"wallet_{wallet_type}"
    try:
        return tr(user_lang(update), key)
    except KeyError:
        return wallet_type


def _account_screen(update: Update) -> tuple[str, InlineKeyboardMarkup]:
    user = store.get_user(update.effective_user.id)
    summary = store.user_task_summary(update.effective_user.id)
    rows = store.list_tasks(limit=200)
    tasks = [task for task in rows if task["user_id"] == update.effective_user.id][:10]
    withdrawals = store.list_withdrawals(user_id=update.effective_user.id, limit=5)
    daily = []
    for category in store.list_categories(active_only=True):
        used = store.daily_category_usage(update.effective_user.id, category["key"])
        if used:
            daily.append(f"{category['icon']} {category['label_ar']}: {used}")
    return ui.account_screen(
        user_lang(update),
        balance_cents=user["balance_cents"] if user else 0,
        points=store.user_points_total(update.effective_user.id),
        per_dollar=POINTS_PER_DOLLAR,
        minimum_cents=MIN_WITHDRAWAL_CENTS,
        accepted=summary["accepted"],
        rejected=summary["rejected"],
        pending=summary["pending"],
        tasks=tasks,
        withdrawals=withdrawals,
        wallet=wallet_label(update, user["wallet_type"] if user else None),
        address=(user["wallet_address"] if user else "") or "",
        daily_usage=daily,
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
    """يعرض شاشة واحدة ثم ينظّف كل ما عداها في المحادثة.

    قاعدة التنظيف: تبقى الشاشة الحالية + رسالة لوحة الأزرار السريعة فقط،
    وتُحذف كل رسائل المستخدم والبوت السابقة (الأوامر، نصوص الأزرار، الصور،
    الشاشات القديمة، الإشعارات السابقة). يتم التنظيف بعد عرض الشاشة الجديدة
    حتى لا يُحذف سياق الرد قبل إرساله.
    """
    text, keyboard = screen
    text = compose_screen(text, context)
    query = update.callback_query
    chat_id = update.effective_chat.id if getattr(update, "effective_chat", None) else None

    if scope == "wizard":
        wizard_id = context.user_data.get("wizard_message_id")
        if wizard_id:
            try:
                await context.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=wizard_id,
                    text=text,
                    reply_markup=keyboard,
                )
                track_message(update, context, wizard_id)
                await clear_previous(update, context, keep_id=wizard_id)
                if query is not None:
                    await query.answer()
                return
            except BadRequest as error:
                if "not modified" in str(error).lower():
                    await clear_previous(update, context, keep_id=wizard_id)
                    if query is not None:
                        await query.answer()
                    return
                context.user_data.pop("wizard_message_id", None)

    if query is not None:
        message = query.message
        keep_id = message.message_id if message is not None else None
        try:
            await query.edit_message_text(text, reply_markup=keyboard)
            track_message(update, context, keep_id)
            await clear_previous(update, context, keep_id=keep_id)
        except BadRequest:
            if message is not None and getattr(message, "caption", None) is not None:
                try:
                    await query.edit_message_caption(text, reply_markup=keyboard)
                    track_message(update, context, keep_id)
                    await clear_previous(update, context, keep_id=keep_id)
                except BadRequest:
                    sent = await message.reply_text(text, reply_markup=keyboard)
                    track_message(update, context, sent.message_id)
                    await clear_previous(update, context, keep_id=sent.message_id)
                    return sent.message_id
            else:
                sent = await message.reply_text(text, reply_markup=keyboard)
                track_message(update, context, sent.message_id)
                await clear_previous(update, context, keep_id=sent.message_id)
                return sent.message_id
        finally:
            try:
                await query.answer()
            except Exception:
                pass
        return None

    sent = await update.message.reply_text(text, reply_markup=keyboard)
    track_message(update, context, sent.message_id)
    await clear_previous(update, context, keep_id=sent.message_id)
    return sent.message_id


async def render_wizard(
    update: Update, context: ContextTypes.DEFAULT_TYPE, screen: tuple[str, InlineKeyboardMarkup]
) -> None:
    """يرسم شاشة المعالج على الرسالة نفسها ثم يحذف كل ما عداها ولوحة الأزرار."""
    text, keyboard = screen
    text = compose_screen(text, context)
    wizard_id = context.user_data.get("wizard_message_id")
    chat_id = update.effective_chat.id if getattr(update, "effective_chat", None) else None
    if wizard_id:
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=wizard_id,
                text=text,
                reply_markup=keyboard,
            )
            track_message(update, context, wizard_id)
            await clear_previous(update, context, keep_id=wizard_id)
            if update.callback_query is not None:
                await update.callback_query.answer()
            return
        except BadRequest as error:
            if "not modified" in str(error).lower():
                await clear_previous(update, context, keep_id=wizard_id)
                if update.callback_query is not None:
                    await update.callback_query.answer()
                return
            context.user_data.pop("wizard_message_id", None)
    if update.message is None:
        # تحديث بزر بلا رسالة معالج معروفة: نحرّر الرسالة التي تحمل الزر.
        await render(update, context, (text, keyboard))
        return
    sent = await update.message.reply_text(text, reply_markup=keyboard)
    track_message(update, context, sent.message_id)
    context.user_data["wizard_message_id"] = sent.message_id
    await clear_previous(update, context, keep_id=sent.message_id)


# ---- لوحة الأوامر السريعة -------------------------------------------------


class KeyboardButton(filters.MessageFilter):
    """يطابق ضغط زر من لوحة الأوامر السريعة فقط (وبلغة أي من اللغتين)."""

    def filter(self, message) -> bool:
        text = (getattr(message, "text", None) or "").strip()
        if not text:
            return False
        return any(ui.keyboard_action(text, lang) is not None for lang in ("ar", "en"))


async def ensure_quick_keyboard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """يرسل لوحة الأوامر السريعة (رسالة دائمة) مرة واحدة أو عند تغيّر اللغة.

    الرسالة التي تحمل اللوحة لا تُحذف أبداً مع تنظيف المحادثة، لأن حذفها
    يزيل لوحة الأزرار من أسفل المحادثة عند المستخدم.
    """
    lang = user_lang(update)
    signature = f"keyboard:{lang}"
    state = _chat_state(update, context)
    if state.get("keyboard_signature") == signature:
        return
    chat_id = update.effective_chat.id
    try:
        sent = await context.bot.send_message(
            chat_id=chat_id,
            text=tr(lang, "keyboard_ready"),
            reply_markup=ui.main_keyboard(lang),
        )
    except Exception as error:  # pragma: no cover - يعتمد على الشبكة
        log.warning("تعذّر إرسال اللوحة السريعة: %s", error)
        return
    old_keyboard = state.get("keyboard")
    new_keyboard = getattr(sent, "message_id", None)
    state["keyboard_signature"] = signature
    # لا نتتبّعها ضمن messages حتى لا يحذفها تنظيف المحادثة.
    state["keyboard"] = new_keyboard
    _save_chat_state(context, state)
    if old_keyboard and old_keyboard != new_keyboard:
        delete = getattr(context.bot, "delete_message", None)
        if delete is not None:
            try:
                await delete(chat_id=chat_id, message_id=old_keyboard)
            except Exception:
                pass


async def dispatch_action(
    update: Update, context: ContextTypes.DEFAULT_TYPE, action: str
) -> int:
    """ينفّذ فعل زر اللوحة السريعة: شاشة واحدة جديدة، وكل ما قبلها يُمسح."""
    # أي خطوة نصية معلّقة تُلغى حتى لا يُفسّر ما يكتبه المستخدم بعد ذلك خطأً.
    for key in (
        "caption_stock_id",
        "pending_photo",
        "photo_message_id",
        "category",
        "withdraw_amount",
        "change_wallet",
    ):
        context.user_data.pop(key, None)

    if action == "balance":
        await render(update, context, _balance_screen(update, context))
        return MENU
    if action == "upload":
        return await act_upload(update, context)
    if action == "caption":
        return await _send_caption_photo(update, context)
    if action == "account":
        await render(update, context, _account_screen(update))
        return MENU
    if action == "withdraw":
        await render(update, context, _withdraw_screen(update))
        return AWAIT_WITHDRAW
    if action == "help":
        await render(update, context, ui.help_screen(user_lang(update)))
        return MENU
    await render(update, context, _menu_screen(update))
    return MENU


async def handle_keyboard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int | None:
    """ضغط زر من لوحة الأوامر السريعة — يفتح الشاشة مباشرة وينظّف ما قبلها."""
    text = (update.message.text or "").strip()
    action = ui.keyboard_action(text, user_lang(update))
    if action is None:
        for candidate in ("ar", "en"):
            action = ui.keyboard_action(text, candidate)
            if action is not None:
                break
    if action is None:
        return None

    user = store.get_user(update.effective_user.id)
    if not user or not user["consent_at"] or not store.is_authorized(update.effective_user.id):
        # أثناء التسجيل: لا شيء يُفتح من اللوحة، وتبقى الخطوة كما هي.
        return None

    try:
        track_message(update, context, getattr(update.message, "message_id", None))
    except Exception:
        pass
    state = await dispatch_action(update, context, action)
    # إن كانت اللوحة لم تُرسل بعد (بعد إعادة تشغيل البوت) نعيد إرسالها.
    await ensure_quick_keyboard(update, context)
    return state


# ---- التسجيل --------------------------------------------------------------


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    context.user_data["bot_chat_id"] = update.effective_chat.id
    referred_by = None
    referral_code = None
    referral_reward = None
    if context.args:
        raw_ref = str(context.args[0]).strip()
        link = None
        if raw_ref.startswith("ref_"):
            link = store.get_referral_link_by_code(raw_ref[4:], active_only=True)
        elif raw_ref.lstrip("-").isdigit():
            link = None
        if link:
            candidate = int(link["user_id"])
            if candidate != user.id and store.get_user(candidate):
                referred_by = candidate
                referral_code = link["code"]
                referral_reward = int(link.get("reward_cents") or 0)
        elif raw_ref.lstrip("-").isdigit():
            candidate = int(raw_ref)
            if candidate != user.id and store.get_user(candidate):
                referred_by = candidate
    store.register_user(
        user.id,
        user.username,
        referred_by,
        referral_link_code=referral_code,
        referral_reward_cents=referral_reward,
    )
    store.update_user_identity(user.id, user.username, getattr(user, "full_name", "") or "")
    current = store.get_user(user.id)
    lang = lang_of(current["language"] if current else None)
    if current and current["banned"]:
        sent = await update.message.reply_text(tr(lang, "banned"))
        track_message(update, context, sent.message_id)
        await clear_previous(update, context, keep_id=sent.message_id)
        return ConversationHandler.END
    if current and current["consent_at"] and store.is_authorized(user.id):
        await render(update, context, _menu_screen(update))
        await ensure_quick_keyboard(update, context)
        return MENU
    text, keyboard = ui.start_screen(lang)
    sent = await update.message.reply_text(text, reply_markup=keyboard)
    track_message(update, context, sent.message_id)
    context.user_data["wizard_message_id"] = sent.message_id
    await clear_previous(update, context, keep_id=sent.message_id)
    return START


async def _after_access(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """بعد التحقق من الكود: المسجَّل يعود للقائمة، والجديد يبدأ التسجيل."""
    user = store.get_user(update.effective_user.id)
    if user and user["consent_at"]:
        await render_wizard(update, context, _menu_screen(update))
        await ensure_quick_keyboard(update, context)
        return MENU
    await render_wizard(update, context, ui.language_screen(user_lang(update)))
    return LANGUAGE


async def begin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """زر «موافق وابدأ»: يسجّل الموافقة ثم يطلب كود الدخول (أو يتخطّاه للمصرّح)."""
    store.register_user(update.effective_user.id, update.effective_user.username)
    store.set_image_consent(update.effective_user.id)
    if store.is_authorized(update.effective_user.id):
        return await _after_access(update, context)
    await render_wizard(update, context, ui.access_code_screen(user_lang(update)))
    return ACCESS


async def on_access_code(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """يستخدم المستخدم كود الدخول؛ الخاطئ يُرفض والمحاولات محدودة."""
    user = update.effective_user
    attempts = int(context.user_data.get("access_attempts", 0))
    if attempts >= MAX_ACCESS_ATTEMPTS:
        sent = await update.message.reply_text(_text(update, "access_locked"))
        track_message(update, context, sent.message_id)
        return ACCESS

    ok, reason = store.redeem_access_code((update.message.text or "").strip(), user.id)
    if ok:
        context.user_data.pop("access_attempts", None)
        return await _after_access(update, context)

    attempts += 1
    context.user_data["access_attempts"] = attempts
    key = {
        "empty": "access_unknown",
        "unknown": "access_unknown",
        "disabled": "access_disabled",
        "exhausted": "access_exhausted",
    }.get(reason, "access_invalid")
    sent = await update.message.reply_text(
        _text(update, key) + "\n" + _text(update, "access_attempts", left=MAX_ACCESS_ATTEMPTS - attempts)
    )
    track_message(update, context, sent.message_id)
    return ACCESS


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


async def _apply_address(update: Update, context: ContextTypes.DEFAULT_TYPE, raw_address: str) -> int:
    """يتحقق من العنوان ثم يحفظه ويقدّم المستخدم للخطوة التالية."""
    wallet_type = context.user_data.get("wallet_type", "")
    address = wallets.normalize(wallet_type, raw_address)
    state = CHANGE_ADDRESS if context.user_data.get("change_wallet") else WALLET_ADDRESS
    reason = wallets.validate(wallet_type, address)
    if reason:
        sent = await update.message.reply_text(
            _text(update, "address_invalid", reason=_text(update, f"address_reason_{reason}"))
        )
        track_message(update, context, sent.message_id)
        return state
    store.set_wallet(update.effective_user.id, wallet_type, address)
    if context.user_data.pop("change_wallet", False):
        set_notice(context, _text(update, "wallet_changed"))
        await render(update, context, _account_screen(update))
        return MENU
    await render_wizard(update, context, ui.terms_screen(user_lang(update)))
    return TERMS


async def save_wallet_address(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """كتابة العنوان نصياً: يُتحقق من صحته قبل الحفظ."""
    return await _apply_address(update, context, (update.message.text or "").strip())


async def on_account_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """صورة في خطوة العنوان: نوجّه المستخدم لإرسال الكود نصياً (باركود شام كاش ليس QR قياسي)."""
    sent = await update.message.reply_text(_text(update, "account_send_text"))
    track_message(update, context, sent.message_id)


async def agree(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """قبول الشروط → القائمة الرئيسية + لوحة الأوامر السريعة."""
    store.complete_onboarding(update.effective_user.id)
    await render_wizard(update, context, _menu_screen(update))
    await ensure_quick_keyboard(update, context)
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
    await ensure_quick_keyboard(update, context)


# ---- القائمة والأوامر ------------------------------------------------------


async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = store.get_user(update.effective_user.id)
    if not user or not user["consent_at"]:
        sent = await update.message.reply_text(_text(update, "no_wallet"))
        track_message(update, context, sent.message_id)
        return ConversationHandler.END
    await render(update, context, _menu_screen(update))
    await ensure_quick_keyboard(update, context)
    return MENU


async def open_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """زر «القائمة» في الشاشات الفرعية."""
    await render(update, context, _menu_screen(update))
    await ensure_quick_keyboard(update, context)
    return MENU


async def act_upload(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """الخطوة الأولى: تحديد نوع الشخص (إن لم يكن معروفاً)، ثم المجموعات."""
    gender = store.get_gender(update.effective_user.id)
    if not gender:
        await render(update, context, ui.gender_screen(user_lang(update)))
        return GENDER
    return await _show_themes(update, context, gender)


async def pick_gender(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """تحديد نوع الشخص ثم عرض المجموعات المناسبة له."""
    gender = update.callback_query.data.split(":", 1)[1]
    if gender not in ("male", "female"):
        await update.callback_query.answer()
        return MENU
    store.set_gender(update.effective_user.id, gender)
    return await _show_themes(update, context, gender)


async def _show_themes(update: Update, context: ContextTypes.DEFAULT_TYPE, gender: str) -> int:
    themes = store.list_themes(active_only=True, gender=gender)
    if not themes:
        set_notice(context, _text(update, "category_unavailable"))
        await render(update, context, _menu_screen(update))
        await ensure_quick_keyboard(update, context)
        return MENU
    await render(update, context, ui.theme_picker_screen(user_lang(update), themes))
    return MENU


async def pick_theme(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """المستوى الثاني: أنواع المجموعة المختارة."""
    theme_key = update.callback_query.data.split(":", 1)[1]
    gender = store.get_gender(update.effective_user.id)
    categories = store.list_categories_by_theme(theme_key, active_only=True, gender=gender)
    if not categories:
        await update.callback_query.answer()
        set_notice(context, _text(update, "category_unavailable"))
        await return_to_menu(update, context)
        return MENU
    usage = {
        category["key"]: store.daily_category_usage(update.effective_user.id, category["key"])
        for category in categories
    }
    title = categories[0].get("theme_title") or theme_key
    await render(
        update,
        context,
        ui.category_picker_screen(
            user_lang(update),
            categories,
            POINTS_PER_DOLLAR,
            usage,
            theme_title=title,
            sent=_sent_types(update.effective_user.id, categories),
        ),
    )
    return MENU


def _is_unlimited_type(category: dict) -> bool:
    """صور جريئة للإناث: مفتوحة بلا حد (دون إشارة إلى ذلك للمستخدم)."""
    return category.get("theme_key") == "adult"


def _sent_types(user_id: int, categories: list[dict]) -> list[str]:
    """الأنواع التي أرسلها المستخدم خلال آخر 24 ساعة."""
    sent = []
    for category in categories:
        if _is_unlimited_type(category):
            continue
        if store.category_sent_recently(user_id, category["key"]):
            sent.append(category["key"])
    return sent


async def pick_category(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """اختيار نوع محدّد ← يطلب صورة واحدة من ذلك النوع."""
    key = update.callback_query.data.split(":", 1)[1]
    category = store.get_category(key)
    if not category or not category["active"]:
        await update.callback_query.answer()
        set_notice(context, _text(update, "category_unavailable"))
        await return_to_menu(update, context)
        return MENU

    limit = category["daily_limit"]
    if limit:
        used = store.daily_category_usage(update.effective_user.id, key)
        if used >= limit:
            await update.callback_query.answer()
            sent = await update.callback_query.message.reply_text(
                _text(update, "category_limit_reached", limit=limit)
            )
            track_message(update, context, sent.message_id)
            return MENU

    if not _is_unlimited_type(category) and store.category_sent_recently(
        update.effective_user.id, key
    ):
        await update.callback_query.answer()
        sent = await update.callback_query.message.reply_text(
            _text(update, "category_already_sent")
        )
        track_message(update, context, sent.message_id)
        return MENU

    context.user_data["category"] = key
    lang = user_lang(update)
    label = category["label_ar"] if lang == "ar" else category["label_en"]
    await render(update, context, ui.upload_screen(lang, label=label))
    return MENU


async def noop(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """عنوان مجموعة (زر بلا وظيفة) — يرد فقط."""
    await update.callback_query.answer()
    return MENU


async def _send_caption_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """يرسل صورة من المخزون ليعتمدها المستخدم ويكتب لها وصفاً."""
    images = store.list_stock(active_only=True)
    if not images:
        set_notice(context, _text(update, "no_stock"))
        await return_to_menu(update, context)
        return MENU
    image = images[0]
    local_photo = await asyncio.to_thread(media_storage.ensure_local, image["file_path"])
    if local_photo is None:
        set_notice(context, _text(update, "no_stock"))
        await return_to_menu(update, context)
        return MENU
    context.user_data["caption_stock_id"] = image["id"]
    # الصورة تصبح الشاشة الحالية: كل ما قبلها يُمسح.
    await clear_previous(update, context)
    with open(local_photo, "rb") as photo:
        sent = await context.bot.send_photo(
            chat_id=update.effective_chat.id,
            photo=photo,
            caption=tr(user_lang(update), "caption_body"),
            reply_markup=InlineKeyboardMarkup([[ui.menu_button(user_lang(update))]]),
        )
    track_message(update, context, getattr(sent, "message_id", None))
    return AWAIT_CAPTION


async def act_caption(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    # نجيب على الزر فوراً حتى لا يبقى مؤشر التحميل معلّقاً أثناء رفع الصورة.
    await update.callback_query.answer()
    return await _send_caption_photo(update, context)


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
    if not await _guard_active(update, context):
        return ConversationHandler.END
    await render(update, context, _balance_screen(update, context))
    return MENU


async def _show_account(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """شاشة «حسابي»."""
    if not await _guard_active(update, context):
        return ConversationHandler.END
    await render(update, context, _account_screen(update))
    return MENU


async def act_account(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await _show_account(update, context)


async def act_withdraw(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _guard_active(update, context):
        return ConversationHandler.END
    await render(update, context, _withdraw_screen(update))
    return AWAIT_WITHDRAW


async def save_caption(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _guard_active(update, context):
        return ConversationHandler.END
    description = (update.message.text or "").strip()
    stock_id = context.user_data.pop("caption_stock_id", None)
    if not stock_id or not description:
        sent = await update.message.reply_text(_text(update, "caption_body"))
        track_message(update, context, sent.message_id)
        return AWAIT_CAPTION
    store.create_task(
        user_id=update.effective_user.id,
        kind="caption",
        stock_id=stock_id,
        description=description,
        points=CAPTION_POINTS,
    )
    set_notice(
        context,
        _text(
            update,
            "submitted_points",
            points=points_text(user_lang(update), CAPTION_POINTS),
            money=f"{store.points_to_cents(CAPTION_POINTS) / 100:.2f}",
        ),
    )
    await return_to_menu(update, context)
    return MENU


async def on_photo_upload(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    current = store.get_user(user.id)
    if not current or not current["consent_at"]:
        return
    if current["banned"]:
        sent = await update.message.reply_text(_text(update, "banned"))
        track_message(update, context, sent.message_id)
        return

    category_key = context.user_data.pop("category", None)
    if not category_key:
        set_notice(context, _text(update, "category_pick_first"))
        await act_upload(update, context)
        return

    category = store.get_category(category_key)
    if not category or not category["active"]:
        set_notice(context, _text(update, "category_unavailable"))
        await return_to_menu(update, context)
        return MENU
    limit = category["daily_limit"] if category else 0
    used = store.daily_category_usage(user.id, category_key)
    if limit and used >= limit:
        sent = await update.message.reply_text(
            _text(update, "category_limit_reached", limit=limit)
        )
        track_message(update, context, sent.message_id)
        return

    photo = update.message.photo[-1]
    telegram_file = await context.bot.get_file(photo.file_id)
    suffix = Path(telegram_file.file_path or "").suffix or ".jpg"
    target = store.MEDIA_DIR / f"task_{user.id}_{photo.file_id}{suffix}"
    await telegram_file.download_to_drive(target)
    try:
        await asyncio.to_thread(media_storage.backup_file, target)
    except Exception:
        pass

    points = 0
    verdict = verification.Verdict(False, 0, ["تعذّر الفحص"])
    if category:
        points = scoring.score_points(target, category["points_min"], category["points_max"])
        verdict = verification.verify_image(
            target,
            points_min=category["points_min"],
            points_max=category["points_max"],
            existing_hashes=store.recent_quality_hashes(user.id),
        )

    # نحفظ رقم رسالة الصورة لحذفها لاحقاً من عند المستخدم.
    context.user_data["photo_message_id"] = update.message.message_id
    # نحفظ بيانات الصورة مؤقتاً حتى يكتب المستخدم الوصف.
    context.user_data["pending_photo"] = {
        "path": str(target),
        "file_id": photo.file_id,
        "category": category_key,
        "points": points,
        "score": verdict.score,
        "note": verdict.note_text,
        "hash": verification.perceptual_hash(target),
        "passed": verdict.passed,
    }
    await render(update, context, ui.describe_screen(user_lang(update)))
    return AWAIT_DESCRIPTION


async def save_description(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """حفظ الوصف ثم إنشاء المهمة بالنقاط المحسوبة."""
    pending = context.user_data.pop("pending_photo", None)
    if not pending:
        sent = await update.message.reply_text(_text(update, "describe_too_short"))
        track_message(update, context, sent.message_id)
        return MENU
    description = (update.message.text or "").strip()
    if len(description.split()) < 3:
        sent = await update.message.reply_text(_text(update, "describe_too_short"))
        track_message(update, context, sent.message_id)
        context.user_data["pending_photo"] = pending
        return AWAIT_DESCRIPTION

    user = update.effective_user
    task_id = store.create_task(
        user_id=user.id,
        kind="upload",
        file_path=pending["path"],
        file_id=pending["file_id"],
        description=description,
        category=pending["category"],
        points=pending["points"],
        quality_score=pending["score"],
        quality_note=pending["note"],
        quality_hash=pending["hash"],
    )
    money = store.points_to_cents(pending["points"]) / 100
    lang = user_lang(update)
    # القرار للمالك في لوحة التحكم — هنا نخبر المستخدم فقط بأن الصورة وصلت.
    set_notice(
        context,
        _text(
            update,
            "submitted_points",
            points=points_text(lang, pending["points"]),
            money=f"{money:.2f}",
        )
        + "\n"
        + _text(update, "photo_received"),
    )
    context.user_data.pop("photo_message_id", None)
    await return_to_menu(update, context)
    return MENU


async def sweep_daily_penalties(context: ContextTypes.DEFAULT_TYPE) -> None:
    """يطبّق خصم 35% على الأيام التي لم يبلغ فيها المستخدم الحد الأدنى (بعد 24 ساعة)."""
    for row in store.due_daily_penalties():
        deducted = store.apply_daily_penalty(
            row["user_id"], row["day"], row["images"], row["points"]
        )
        if not deducted:
            continue
        user = store.get_user(row["user_id"])
        if not user:
            continue
        language = user["language"] if user["language"] in T else "ar"
        try:
            await context.bot.send_message(
                chat_id=user["telegram_id"],
                text=T[language]["daily_penalty_notice"].format(
                    points=deducted, images=row["images"], min=DAILY_MIN_IMAGES
                ),
            )
        except Exception as error:  # pragma: no cover - يعتمد على الشبكة
            log.warning("تعذّر إرسال إشعار خصم اليومية: %s", error)


async def recheck(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """طلب إعادة مراجعة مهمة مرفوضة."""
    task_id = update.callback_query.data.split(":", 1)[1]
    task = store.get_task(task_id)
    if not task or task["user_id"] != update.effective_user.id or task["status"] != "rejected":
        await update.callback_query.answer()
        return MENU
    store.reopen_task(task_id)
    set_notice(context, _text(update, "task_reopened_note", id=task_id[:8]))
    await _show_account(update, context)
    return MENU


async def withdraw_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _guard_active(update, context):
        return ConversationHandler.END
    user = store.get_user(update.effective_user.id)
    if context.args and context.args[0].lstrip("-").isdigit():
        context.user_data["withdraw_amount"] = int(context.args[0])
        return await save_withdraw(update, context)
    await render(update, context, _withdraw_screen(update))
    return AWAIT_WITHDRAW


async def save_withdraw(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await _guard_active(update, context):
        return ConversationHandler.END
    raw = (update.message.text or "").strip()
    amount = context.user_data.pop("withdraw_amount", None)
    if amount is None:
        if not raw.lstrip("-").isdigit():
            sent = await update.message.reply_text(_text(update, "invalid_number"))
            track_message(update, context, sent.message_id)
            return AWAIT_WITHDRAW
        amount = int(raw)
    user = store.get_user(update.effective_user.id)
    if not user or not user["wallet_address"]:
        sent = await update.message.reply_text(_text(update, "no_wallet"))
        track_message(update, context, sent.message_id)
        return MENU
    if amount < MIN_WITHDRAWAL_CENTS:
        sent = await update.message.reply_text(
            _text(update, "min_withdraw", amount=f"{MIN_WITHDRAWAL_CENTS / 100:.2f}")
        )
        track_message(update, context, sent.message_id)
        return MENU
    if amount > user["balance_cents"]:
        sent = await update.message.reply_text(_text(update, "no_balance"))
        track_message(update, context, sent.message_id)
        return MENU
    store.create_withdrawal(
        user["telegram_id"], amount, user["wallet_type"] or "", user["wallet_address"] or ""
    )
    set_notice(context, _text(update, "withdraw_done"))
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


def _notification_id(command: dict) -> int | None:
    try:
        payload = json.loads(command.get("payload") or "{}")
        raw = payload.get("notification_id")
        return int(raw) if raw else None
    except (TypeError, ValueError):
        return None


async def process_commands(context: ContextTypes.DEFAULT_TYPE) -> None:
    """ينفّذ الأوامر المعلّقة — كل أمر بمهلة مستقلة حتى لا يوقف الطابور."""
    for command in store.pending_commands("bot"):
        try:
            await asyncio.wait_for(_run_command(context, command), timeout=COMMAND_TIMEOUT)
        except asyncio.TimeoutError:
            log.warning("انتهت مهلة الأمر %s (%s)", command["id"], command["action"])
            notification_id = _notification_id(command)
            if notification_id:
                store.mark_notification_failed(notification_id, "انتهت مهلة الإرسال")
            store.finish_command(command["id"], False, "انتهت المهلة")
        except Exception as exc:
            log.warning("فشل الأمر %s: %s", command["id"], exc)
            notification_id = _notification_id(command)
            if notification_id:
                store.mark_notification_failed(notification_id, str(exc))
            store.finish_command(command["id"], False, str(exc))


async def _run_command(context: ContextTypes.DEFAULT_TYPE, command: dict) -> None:
    message = store.get_message(command["message_id"]) if command["message_id"] else None
    payload = json.loads(command["payload"] or "{}")
    action = command["action"]
    if action == "notify":
        user = store.get_user(int(payload["user_id"]))
        if not user:
            raise ValueError("المستخدم غير موجود")
        notification_id = _notification_id(command)
        kwargs = {}
        if payload.get("reply_to_message_id"):
            try:
                kwargs["reply_to_message_id"] = int(payload["reply_to_message_id"])
            except (TypeError, ValueError):
                pass
        try:
            sent = await context.bot.send_message(
                chat_id=user["telegram_id"], text=payload["text"], **kwargs
            )
        except Exception as exc:
            if notification_id:
                store.mark_notification_failed(notification_id, str(exc))
            low = str(exc).lower()
            if any(
                hint in low
                for hint in ("blocked", "chat not found", "forbidden", "deactivated", "kicked")
            ):
                store.set_user_blocked(user["telegram_id"], True, str(exc))
            raise
        if notification_id:
            store.mark_notification_sent(
                notification_id, int(getattr(sent, "message_id", 0) or 0) or None
            )
        try:
            remember_chat_message(
                int(user["telegram_id"]), int(getattr(sent, "message_id", 0) or 0) or None
            )
        except Exception:
            pass
        if user.get("blocked_bot"):
            store.set_user_blocked(user["telegram_id"], False)
    elif action in {"notify_accepted", "notify_rejected"}:
        user = store.get_user(int(payload["user_id"]))
        if not user:
            raise ValueError("المستخدم غير موجود")
        key = "accepted" if action == "notify_accepted" else "rejected"
        amount = f"{payload.get('amount_cents', 0) / 100:.2f}"
        await context.bot.send_message(
            chat_id=user["telegram_id"],
            text=T[lang_of(user["language"])][key].format(amount=amount),
        )
    elif action == "recheck_notify":
        user = store.get_user(int(payload["user_id"]))
        if not user:
            raise ValueError("المستخدم غير موجود")
        await context.bot.send_message(
            chat_id=user["telegram_id"], text=T[lang_of(user["language"])]["reopened"]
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
        try:
            await asyncio.to_thread(media_storage.backup_file, target)
        except Exception:
            pass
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


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """يسجّل أي فشل بدل ابتلاعه بصمت."""
    log.error("فشل معالجة تحديث: %s", context.error, exc_info=context.error)


async def sync_user_identities(context: ContextTypes.DEFAULT_TYPE) -> None:
    """يجلب اسم واسم مستخدم الحساب من تيليجرام لكل مستخدم ناقص البيانات."""
    for item in store.users_missing_identity(limit=300):
        user_id = int(item["telegram_id"])
        try:
            chat = await context.bot.get_chat(user_id)
        except Exception:
            continue
        username = getattr(chat, "username", None) or ""
        full_name = " ".join(
            filter(None, [getattr(chat, "first_name", ""), getattr(chat, "last_name", "")])
        ) or getattr(chat, "full_name", "") or ""
        if username or full_name:
            try:
                store.update_user_identity(user_id, username or None, full_name or None)
            except Exception:
                continue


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
    # لوحة الأوامر السريعة تُفحص قبل أي معالج نصي حتى لا يُفسّر ضغط الزر
    # كعنوان محفظة أو وصف صورة أو مبلغ سحب.
    keyboard_handler = MessageHandler(KeyboardButton(), handle_keyboard)
    wizard_handlers = [keyboard_handler] + common_handlers + [
        CallbackQueryHandler(begin, pattern="^start$"),
        CallbackQueryHandler(set_language, pattern="^lang:"),
        CallbackQueryHandler(choose_wallet, pattern="^wallet:"),
        CallbackQueryHandler(agree, pattern="^agree$"),
    ]
    menu_handlers = [keyboard_handler] + common_handlers + [
        CallbackQueryHandler(act_upload, pattern="^act:upload$"),
        CallbackQueryHandler(act_caption, pattern="^act:caption$"),
        CallbackQueryHandler(act_balance, pattern="^act:balance$"),
        CallbackQueryHandler(act_account, pattern="^act:account$"),
        CallbackQueryHandler(act_withdraw, pattern="^act:withdraw$"),
        CallbackQueryHandler(act_help, pattern="^act:help$"),
        CallbackQueryHandler(act_change_wallet, pattern="^act:change_wallet$"),
        CallbackQueryHandler(pick_category, pattern="^cat:"),
        CallbackQueryHandler(pick_theme, pattern="^theme:"),
        CallbackQueryHandler(pick_gender, pattern="^gender:"),
        CallbackQueryHandler(noop, pattern="^noop$"),
        CallbackQueryHandler(recheck, pattern="^recheck:"),
    ]
    change_handlers = [keyboard_handler] + common_handlers + [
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
            + [
                MessageHandler(filters.TEXT & ~filters.COMMAND, save_wallet_address),
                MessageHandler(filters.PHOTO, on_account_photo),
            ],
            TERMS: wizard_handlers,
            MENU: menu_handlers + [MessageHandler(filters.PHOTO, on_photo_upload)],
            AWAIT_CAPTION: [keyboard_handler]
            + common_handlers
            + [MessageHandler(filters.TEXT & ~filters.COMMAND, save_caption)],
            AWAIT_WITHDRAW: [keyboard_handler]
            + common_handlers
            + [MessageHandler(filters.TEXT & ~filters.COMMAND, save_withdraw)],
            CHANGE_WALLET: change_handlers,
            CHANGE_ADDRESS: [keyboard_handler]
            + common_handlers
            + [
                MessageHandler(filters.TEXT & ~filters.COMMAND, save_wallet_address),
                MessageHandler(filters.PHOTO, on_account_photo),
            ],
            ACCESS: [
                keyboard_handler,
                MessageHandler(filters.TEXT & ~filters.COMMAND, on_access_code),
            ],
            GENDER: [
                keyboard_handler,
                CallbackQueryHandler(pick_gender, pattern="^gender:"),
                CallbackQueryHandler(open_menu, pattern="^menu$"),
            ],
            AWAIT_DESCRIPTION: [keyboard_handler]
            + common_handlers
            + [MessageHandler(filters.TEXT & ~filters.COMMAND, save_description)],
        },
        fallbacks=[],
        allow_reentry=True,
    )
    # التقاط صامت لكل رسالة/زر من المستخدم في مجموعة سابقة (group=-1)
    # حتى لا يتعطّل أي تدفق قائم، ودون إرسال أي رد للمستخدم.
    application.add_handler(
        MessageHandler(filters.ChatType.PRIVATE, log_incoming_message),
        group=-1,
    )
    application.add_handler(CallbackQueryHandler(log_incoming_callback), group=-1)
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
    application.job_queue.run_repeating(sweep_daily_penalties, interval=1800, first=120)
    application.job_queue.run_repeating(sync_user_identities, interval=21600, first=45)
    return application


def main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("أضف BOT_TOKEN إلى .env أولاً.")
    build_application().run_polling()


if __name__ == "__main__":
    main()
