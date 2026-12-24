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


async def execute_command(personal, command: dict) -> None:
    command_id = command["id"]
    action = command["action"]
    message = store.get_message(command["message_id"]) if command["message_id"] else None
    if not message:
        store.finish_command(command_id, False, "الرسالة غير موجودة")
        return

    payload = json.loads(command["payload"] or "{}")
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
