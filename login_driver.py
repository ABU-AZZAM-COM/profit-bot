"""تشغيل لمرة واحدة لإنشاء جلسة TDLib محفوظة.

يقرأ البيانات من ملف مؤقت في مجلد الجلسة، ويُحذف الملف فور استهلاكه.
بعد نجاح التفويض يُغلق العميل ويحفظ TDLib الجلسة في tdlib_db/.
"""

import json
import time
from pathlib import Path

import tdjson

from tdlib_client import TdClient, log

INPUT_FILE = Path(
    r"C:\Users\AZZAM\AppData\Local\Temp\opencode\tdlib_login.json"
)


class LoginDriver(TdClient):
    def __init__(self) -> None:
        super().__init__()
        self.done = False

    def _read(self, kind: str) -> str:
        while not self.done:
            if INPUT_FILE.exists():
                try:
                    data = json.loads(INPUT_FILE.read_text(encoding="utf-8"))
                    if data.get("kind") == kind:
                        value = str(data.get("value", "")).strip()
                        INPUT_FILE.unlink(missing_ok=True)
                        if value:
                            return value
                except (OSError, ValueError):
                    pass
            time.sleep(0.5)
        return ""

    def handle_authorization(self, state: str) -> None:
        if state == "authorizationStateWaitTdlibParameters":
            self.set_parameters()
        elif state == "authorizationStateWaitPhoneNumber":
            phone = self._read("phone")
            if phone:
                self.send({"@type": "setAuthenticationPhoneNumber", "phone_number": phone})
        elif state == "authorizationStateWaitCode":
            code = self._read("code")
            if code:
                self.send({"@type": "checkAuthenticationCode", "code": code})
        elif state == "authorizationStateWaitPassword":
            password = self._read("password")
            if password:
                self.send({"@type": "checkAuthenticationPassword", "password": password})
        elif state == "authorizationStateReady":
            self.authorized = True
            log.info("AUTHORIZED_READY")
            self.done = True
            self.send({"@type": "close"})
        elif state == "authorizationStateWaitRegistration":
            log.warning("الحساب يحتاج تسجيلاً جديداً؛ أوقفنا هنا.")
            self.done = True
        elif state == "authorizationStateClosed":
            log.warning("تم إغلاق جلسة TDLib.")
            self.done = True
        else:
            log.info("حالة تفويض أخرى: %s", state)

    def run(self) -> None:
        from config import API_HASH, API_ID

        if not API_ID or not API_HASH:
            raise SystemExit("API_ID / API_HASH غير موجودين في .env")
        from tdlib_client import DB_DIR, FILES_DIR

        DB_DIR.mkdir(exist_ok=True)
        FILES_DIR.mkdir(exist_ok=True)
        INPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
        INPUT_FILE.unlink(missing_ok=True)
        tdjson.td_execute(
            json.dumps({"@type": "setLogVerbosityLevel", "new_verbosity_level": 0}).encode("utf-8")
        )
        self.send({"@type": "getAuthorizationState"})
        while not self.done:
            event = self.receive()
            if event:
                self.handle_event(event)


if __name__ == "__main__":
    LoginDriver().run()
