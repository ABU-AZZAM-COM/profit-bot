"""مكيّف الحساب الشخصي عبر جلسة Pyrogram MTProto المحفوظة.

يستقبل رسائل الحساب الشخصي في صندوق الوارد المشترك، وينفّذ أوامر
اللوحة: reply / mark / save / forward / delete.
"""

import asyncio

try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

import json
import logging
from pathlib import Path

from pyrogram import Client

from config import API_HASH, API_ID, FORWARD_CHAT_ID, PYROGRAM_SESSION_STRING
import media_storage
import store

BASE_DIR = Path(__file__).resolve().parent
SESSION_NAME = str(BASE_DIR / "profit_user")
INSPECT_DIR = BASE_DIR / "inspect_out"

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("personal")

client = Client(
    SESSION_NAME,
    int(API_ID),
    API_HASH,
    workers=4,
    session_string=PYROGRAM_SESSION_STRING or None,
)

_MEDIA_ATTRS = ("photo", "video", "document", "audio", "animation", "voice", "video_note", "sticker")


def _media_info(message) -> tuple[str | None, str | None]:
    for attr in _MEDIA_ATTRS:
        media = getattr(message, attr, None)
        if media is not None:
            return attr, str(media.file_id)
    return None, None


@client.on_message
async def capture_message(_client, message) -> None:
    if message.service:
        return

    media_type, file_id = _media_info(message)
    text = message.text or message.caption or ""
    chat = message.chat
    sender = message.from_user.id if message.from_user else chat.id
    chat_title = chat.title or getattr(chat, "first_name", "") or ""

    message_id = store.add_message(
        source="user",
        chat_id=str(chat.id),
        chat_title=chat_title,
        sender=str(sender),
        text=text,
        media_type=media_type,
        media_file_id=file_id,
        message_ref=str(message.id),
    )

    if media_type:
        target = store.MEDIA_DIR / f"user_{message_id[:8]}"
        try:
            path = await _client.download_media(message, file_name=str(target))
            if path:
                store.set_media_path(message_id, str(Path(path).resolve()))
                try:
                    await asyncio.to_thread(media_storage.backup_file, path)
                except Exception:
                    pass
        except Exception as error:
            log.warning("تعذّر تنزيل مرفق الرسالة %s: %s", message_id, error)


def _button_info(button) -> dict:
    # Pyrogram 2.0.106 يعيد أزرار ReplyKeyboardMarkup كنصوص خام (str) لا ككائنات.
    if isinstance(button, str):
        return {"text": button}
    web_app = getattr(button, "web_app", None)
    return {
        "text": getattr(button, "text", "") or "",
        "callback_data": getattr(button, "callback_data", None),
        "url": getattr(button, "url", None) or getattr(web_app, "url", None),
    }


def _markup_info(message) -> dict | None:
    markup = getattr(message, "reply_markup", None)
    if not markup:
        return None
    result = {}
    for attr in ("inline_keyboard", "keyboard"):
        rows = getattr(markup, attr, None)
        if rows:
            result[attr] = [[_button_info(button) for button in row] for row in rows]
    return result or None


def _message_info(message) -> dict:
    sender = getattr(message, "from_user", None)
    media = next((attr for attr in _MEDIA_ATTRS if getattr(message, attr, None) is not None), None)
    return {
        "id": message.id,
        "date": str(getattr(message, "date", "")),
        "out": bool(getattr(message, "out", False)),
        "sender_id": getattr(sender, "id", None),
        "sender_name": " ".join(
            part for part in (
                getattr(sender, "first_name", None),
                getattr(sender, "last_name", None),
            ) if part
        ) or None,
        "text": (message.text or message.caption or "")[:8000],
        "media": media,
        "keyboard": _markup_info(message),
        "reply_to": getattr(getattr(message, "reply_to_message", None), "id", None),
    }


async def _resolve_chat(personal, chat_id):
    """يحلّ معرف المحادثة (رقم أو @username) ويهيّئ ذاكرة الأقران في Pyrogram بعد إعادة التشغيل."""
    if isinstance(chat_id, str) and not chat_id.lstrip("-").isdigit():
        lookup = chat_id.lstrip("@")
    else:
        lookup = int(chat_id)
    try:
        return await personal.get_chat(lookup)
    except Exception:
        # بعد إعادة تشغيل Render تكون ذاكرة الأقران فارغة؛ قراءة المحادثات تعيد بناءها.
        async for _dialog in personal.get_dialogs(limit=300):
            pass
        return await personal.get_chat(lookup)


async def _run_inspect(personal, payload: dict) -> dict:
    """فحص قراءة فقط داخل جلسة الحساب الشخصية نفسها (دون فتح جلسة ثانية)."""
    op = str(payload.get("op", ""))
    if op == "dialogs":
        limit = max(1, min(int(payload.get("limit", 150)), 300))
        items = []
        async for dialog in personal.get_dialogs(limit=limit):
            chat = dialog.chat
            last = getattr(dialog, "top_message", None) or getattr(dialog, "message", None)
            items.append(
                {
                    "chat_id": chat.id,
                    "title": chat.title or getattr(chat, "first_name", "") or "",
                    "username": getattr(chat, "username", None),
                    "type": str(getattr(chat, "type", "")),
                    "is_bot": bool(getattr(chat, "is_bot", False)),
                    "unread": int(
                        getattr(dialog, "unread_messages_count", None)
                        if getattr(dialog, "unread_messages_count", None) is not None
                        else getattr(dialog, "unread_count", 0) or 0
                    ),
                    "last_text": (last.text or last.caption or "")[:200] if last else "",
                    "last_date": str(getattr(last, "date", "")) if last else "",
                }
            )
        return {"op": op, "items": items}

    if op == "history":
        chat_id = payload.get("chat_id")
        if chat_id is None:
            raise ValueError("chat_id مطلوب")
        chat = await _resolve_chat(personal, chat_id)
        limit = max(1, min(int(payload.get("limit", 60)), 150))
        items = []
        async for message in personal.get_chat_history(chat.id, limit=limit):
            items.append(_message_info(message))
        return {"op": op, "chat_id": str(chat.id), "items": items}

    if op == "chat":
        chat_id = payload.get("chat_id")
        if chat_id is None:
            raise ValueError("chat_id مطلوب")
        chat = await _resolve_chat(personal, chat_id)
        return {
            "op": op,
            "items": [
                {
                    "chat_id": chat.id,
                    "title": chat.title or getattr(chat, "first_name", "") or "",
                    "username": getattr(chat, "username", None),
                    "type": str(getattr(chat, "type", "")),
                    "is_bot": bool(getattr(chat, "is_bot", False)),
                    "description": getattr(chat, "description", None),
                    "members_count": getattr(chat, "members_count", None),
                }
            ],
        }

    if op == "send":
        chat = await _resolve_chat(personal, payload.get("chat_id"))
        text = str(payload.get("text", "")).strip()
        if not text:
            raise ValueError("نص الرسالة مطلوب")
        sent = await personal.send_message(chat.id, text)
        wait = max(0, min(int(payload.get("wait", 4)), 20))
        await asyncio.sleep(wait)
        limit = max(1, min(int(payload.get("limit", 6)), 15))
        items = []
        async for message in personal.get_chat_history(chat.id, limit=limit):
            items.append(_message_info(message))
        return {
            "op": op,
            "chat_id": str(chat.id),
            "sent_id": sent.id,
            "items": items,
        }

    raise ValueError(f"عملية فحص غير معروفة: {op}")


async def execute_command(personal, command: dict) -> None:
    command_id = command["id"]
    action = command["action"]
    payload = json.loads(command["payload"] or "{}")
    if action == "inspect":
        try:
            data = await _run_inspect(personal, payload)
            INSPECT_DIR.mkdir(parents=True, exist_ok=True)
            (INSPECT_DIR / f"{command_id}.json").write_text(
                json.dumps(data, ensure_ascii=False), encoding="utf-8"
            )
            store.finish_command(
                command_id, True, f"inspect:{data['op']} items={len(data['items'])}"[:500]
            )
        except Exception as error:
            store.finish_command(command_id, False, str(error)[:500])
            log.warning("فشل الفحص %s: %s", command_id, error)
        return

    message = store.get_message(command["message_id"]) if command["message_id"] else None
    if not message:
        store.finish_command(command_id, False, "الرسالة غير موجودة")
        return

    chat_id = int(message["chat_id"])
    message_ref = int(message["message_ref"])

    try:
        if action == "reply":
            await personal.send_message(chat_id, payload["text"])
            result = "تم إرسال الرد"

        elif action == "mark":
            store.set_message_status(message["id"], "done")
            result = "تم تحديث الحالة"

        elif action == "save":
            original = await personal.get_messages(chat_id, message_ref)
            if original is None:
                raise ValueError("الرسالة الأصلية غير متاحة")
            target = store.MEDIA_DIR / f"user_{message['id'][:8]}"
            path = await personal.download_media(original, file_name=str(target))
            if not path:
                raise ValueError("لا يوجد مرفق قابل للتنزيل")
            store.set_media_path(message["id"], str(Path(path).resolve()))
            try:
                await asyncio.to_thread(media_storage.backup_file, path)
            except Exception:
                pass
            result = "تم حفظ المرفق"

        elif action == "forward":
            if not FORWARD_CHAT_ID:
                raise ValueError("FORWARD_CHAT_ID غير مضبوط في .env")
            await personal.forward_messages(
                chat_id=int(FORWARD_CHAT_ID),
                from_chat_id=chat_id,
                message_ids=[message_ref],
            )
            result = "تمت إعادة التوجيه"

        elif action == "delete":
            await personal.delete_messages(chat_id, [message_ref])
            result = "تم الحذف"

        else:
            raise ValueError(f"إجراء غير معروف: {action}")

        store.finish_command(command_id, True, result)

    except Exception as error:
        store.finish_command(command_id, False, str(error)[:500])
        log.warning("فشل الأمر %s (%s): %s", command_id, action, error)


async def command_loop(personal) -> None:
    while True:
        for command in store.pending_commands("user"):
            await execute_command(personal, command)
        await asyncio.sleep(1)


async def main() -> None:
    store.init()
    async with client:
        loop_task = asyncio.create_task(command_loop(client))
        log.info("جلسة الحساب الشخصية جاهزة عبر Pyrogram")
        print("PERSONAL_READY", flush=True)
        try:
            await asyncio.Event().wait()
        finally:
            loop_task.cancel()


if __name__ == "__main__":
    asyncio.run(main())
