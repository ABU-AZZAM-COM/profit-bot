"""مكيّف حساب تليجرام الشخصي عبر TDLib: استقبال موحّد وتنفيذ الأوامر.

واجهات TDLib المستخدمة موثّقة في:
https://core.telegram.org/tdlib/getting-started
"""

import json
import logging
import shutil
import time
from pathlib import Path

import tdjson

from config import API_HASH, API_ID, FORWARD_CHAT_ID
import store

BASE_DIR = Path(__file__).resolve().parent
DB_DIR = BASE_DIR / "tdlib_db"
FILES_DIR = BASE_DIR / "tdlib_files"

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s", level=logging.INFO
)
log = logging.getLogger("tdlib")


class TdClient:
    def __init__(self) -> None:
        self.client_id = tdjson.td_create_client_id()
        self.authorized = False
        self.pending_downloads: dict[int, str] = {}

    def send(self, query: dict) -> None:
        tdjson.td_send(self.client_id, json.dumps(query).encode("utf-8"))

    def receive(self, timeout: float = 1.0) -> dict | None:
        raw = tdjson.td_receive(timeout)
        if not raw:
            return None
        return json.loads(raw)

    def set_parameters(self) -> None:
        self.send(
            {
                "@type": "setTdlibParameters",
                "use_test_dc": False,
                "database_directory": str(DB_DIR),
                "files_directory": str(FILES_DIR),
                "use_file_database": True,
                "use_chat_info_database": True,
                "use_message_database": True,
                "use_secret_chats": False,
                "api_id": int(API_ID),
                "api_hash": API_HASH,
                "system_language_code": "ar",
                "device_model": "Windows PC",
                "system_version": "Windows",
                "application_version": "1.0",
            }
        )

    def handle_authorization(self, state: str) -> None:
        if state == "authorizationStateWaitTdlibParameters":
            self.set_parameters()
        elif state == "authorizationStateWaitPhoneNumber":
            phone = input("أدخل رقم هاتفك بالصيغة الدولية (مثال +966...): ").strip()
            self.send({"@type": "setAuthenticationPhoneNumber", "phone_number": phone})
        elif state == "authorizationStateWaitCode":
            code = input("أدخل رمز التحقق الذي وصلك: ").strip()
            self.send({"@type": "checkAuthenticationCode", "code": code})
        elif state == "authorizationStateWaitPassword":
            password = input("أدخل كلمة مرور التحقق بخطوتين: ").strip()
            self.send({"@type": "checkAuthenticationPassword", "password": password})
        elif state == "authorizationStateReady":
            self.authorized = True
            log.info("تم تسجيل الدخول بحساب تليجرام الشخصي.")
        elif state == "authorizationStateWaitRegistration":
            log.warning("الحساب يحتاج تسجيلاً جديداً؛ أوقفنا هنا.")
        elif state == "authorizationStateClosed":
            log.warning("تم إغلاق جلسة TDLib.")
        else:
            log.info("حالة تفويض أخرى: %s", state)

    def store_message(self, message: dict) -> None:
        content = message.get("content", {})
        content_type = content.get("@type")

        text = ""
        media_type = None
        file_id = None

        if content_type == "messageText":
            text = content.get("text", {}).get("text", "")
        else:
            text = content.get("caption", {}).get("text", "")
            if content_type == "messagePhoto":
                media_type = "photo"
                sizes = content.get("photo", {}).get("sizes", [])
                if sizes:
                    file_id = sizes[-1].get("file", {}).get("id")
            elif content_type == "messageDocument":
                media_type = "document"
                file_id = content.get("document", {}).get("document", {}).get("id")

        sender = message.get("sender_user_id") or message.get("sender_chat_id") or ""
        message_id = store.add_message(
            source="user",
            chat_id=message.get("chat_id", ""),
            sender=str(sender),
            text=text,
            media_type=media_type,
            media_file_id=str(file_id) if file_id is not None else None,
            message_ref=str(message.get("id", "")),
        )

        if file_id is not None:
            self.pending_downloads[int(file_id)] = message_id
            self.send(
                {
                    "@type": "downloadFile",
                    "file_id": int(file_id),
                    "priority": 16,
                    "offset": 0,
                    "limit": 0,
                    "synchronous": False,
                }
            )

    def handle_file_update(self, file_data: dict) -> None:
        file_id = file_data.get("id")
        message_id = self.pending_downloads.get(file_id)
        if not message_id:
            return
        local = file_data.get("local", {})
        if local.get("is_downloading_completed") and local.get("path"):
            source = Path(local["path"])
            if source.exists():
                target = store.MEDIA_DIR / f"{message_id[:8]}{source.suffix}"
                shutil.copy2(source, target)
                store.set_media_path(message_id, str(target))
            self.pending_downloads.pop(file_id, None)

    def handle_event(self, event: dict) -> None:
        event_type = event.get("@type")
        if event_type == "error":
            extra = str(event.get("@extra", ""))
            message = event.get("message", "خطأ غير محدد")
            if extra.startswith("cmd:"):
                try:
                    store.finish_command(int(extra[4:]), False, message)
                except ValueError:
                    pass
            else:
                log.error("خطأ من TDLib: %s", message)
            return

        if event_type == "updateAuthorizationState":
            state = event.get("authorization_state", {}).get("@type", "")
            if state:
                self.handle_authorization(state)
            return

        if not self.authorized:
            return

        if event_type == "updateNewMessage":
            self.store_message(event.get("message", {}))
        elif event_type == "updateFile":
            self.handle_file_update(event.get("file", {}))

    def poll_commands(self) -> None:
        if not self.authorized:
            return
        for command in store.pending_commands("user"):
            message = store.get_message(command["message_id"])
            if not message:
                store.finish_command(command["id"], False, "الرسالة غير موجودة")
                continue
            payload = json.loads(command["payload"] or "{}")
            action = command["action"]
            extra = f"cmd:{command['id']}"
            result = "تم"
            try:
                if action == "reply":
                    self.send(
                        {
                            "@type": "sendMessage",
                            "@extra": extra,
                            "chat_id": int(message["chat_id"]),
                            "input_message_content": {
                                "@type": "inputMessageText",
                                "text": {"text": payload["text"], "entities": []},
                            },
                        }
                    )
                elif action == "mark":
                    store.set_message_status(message["id"], "done")
                elif action == "save":
                    if not message["media_file_id"]:
                        raise ValueError("لا يوجد مرفق لهذه الرسالة")
                    self.send(
                        {
                            "@type": "downloadFile",
                            "@extra": extra,
                            "file_id": int(message["media_file_id"]),
                            "priority": 16,
                            "offset": 0,
                            "limit": 0,
                            "synchronous": False,
                        }
                    )
                    result = "تم طلب التنزيل"
                elif action == "forward":
                    if not FORWARD_CHAT_ID:
                        raise ValueError("FORWARD_CHAT_ID غير مضبوط في .env")
                    self.send(
                        {
                            "@type": "forwardMessages",
                            "@extra": extra,
                            "chat_id": int(FORWARD_CHAT_ID),
                            "from_chat_id": int(message["chat_id"]),
                            "message_ids": [int(message["message_ref"])],
                            "send_copy": False,
                            "remove_caption": False,
                        }
                    )
                elif action == "delete":
                    self.send(
                        {
                            "@type": "deleteMessages",
                            "@extra": extra,
                            "chat_id": int(message["chat_id"]),
                            "message_ids": [int(message["message_ref"])],
                            "revoke": False,
                        }
                    )
                else:
                    raise ValueError(f"إجراء غير معروف: {action}")
                store.finish_command(command["id"], True, result)
            except Exception as exc:
                log.warning("فشل الأمر %s: %s", command["id"], exc)
                store.finish_command(command["id"], False, str(exc))

    def run(self) -> None:
        DB_DIR.mkdir(exist_ok=True)
        FILES_DIR.mkdir(exist_ok=True)
        self.send({"@type": "getAuthorizationState"})
        last_poll = 0.0
        while True:
            event = self.receive()
            if event:
                self.handle_event(event)
            now = time.monotonic()
            if now - last_poll >= 1.0:
                self.poll_commands()
                last_poll = now


def main() -> None:
    if not API_ID or not API_HASH:
        raise SystemExit("أضف API_ID و API_HASH إلى ملف .env أولاً.")
    TdClient().run()


if __name__ == "__main__":
    main()
