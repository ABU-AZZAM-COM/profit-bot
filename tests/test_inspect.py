"""اختبارات أداة الفحص الآمنة لجلسة Pyrogram (قراءة المحادثات والأزرار)."""

import asyncio
import json

from fastapi.testclient import TestClient

import dashboard
import pyrogram_client
import store

client = TestClient(dashboard.app)


def test_inspect_endpoint_creates_command_and_reads_result(tmp_path, monkeypatch):
    captured = {}

    def fake_add_command(message_id, source, action, payload=None):
        captured.update({"source": source, "action": action, "payload": payload})
        return 4321

    monkeypatch.setattr(store, "add_command", fake_add_command)
    monkeypatch.setattr(store, "get_command", lambda cid: {
        "id": cid, "action": "inspect", "status": "done", "result": "inspect:history items=1"
    })
    monkeypatch.setattr(dashboard, "INSPECT_DIR", tmp_path)
    (tmp_path / "4321.json").write_text(
        json.dumps({"op": "history", "items": [{"id": 7, "text": "أهلاً"}]}, ensure_ascii=False),
        encoding="utf-8",
    )

    response = client.post("/api/inspect", json={"op": "history", "chat_id": "shouf_wajma", "limit": 30})
    assert response.status_code == 200
    assert response.json() == {"ok": True, "id": 4321, "status": "pending"}
    assert captured["source"] == "user"
    assert captured["action"] == "inspect"
    assert captured["payload"] == {"op": "history", "chat_id": "shouf_wajma", "limit": 30}

    result = client.get("/api/inspect/4321")
    assert result.status_code == 200
    body = result.json()
    assert body["status"] == "done"
    assert body["data"]["items"][0]["text"] == "أهلاً"


def test_inspect_validation():
    assert client.post("/api/inspect", json={"op": "unknown"}).status_code == 400
    assert client.get("/api/inspect/99999999").status_code == 404


class _FakeButton:
    def __init__(self, text, callback_data=None, url=None):
        self.text = text
        self.callback_data = callback_data
        self.url = url


class _FakeChat:
    def __init__(self, chat_id, title, username=None):
        self.id = chat_id
        self.title = title
        self.username = username
        self.first_name = None
        self.type = "bot"
        self.is_bot = True
        self.description = "وصف الروبوت"
        self.members_count = None


class _FakeMessage:
    def __init__(self, mid, text):
        self.id = mid
        self.date = "2026-12-26 10:00:00"
        self.out = False
        self.from_user = None
        self.text = text
        self.caption = None
        self.photo = None
        self.reply_to_message = None
        self.reply_markup = type(
            "Markup", (), {"inline_keyboard": [[_FakeButton("🎁 اجمع", "collect"), _FakeButton("ℹ️ مساعدة", url="https://t.me/x")]]}
        )()


class _FakeDialog:
    def __init__(self, chat, message):
        self.chat = chat
        self.top_message = message
        self.unread_messages_count = 2


class _FakePersonal:
    def __init__(self, fail_first_chat=False):
        self.fail_first_chat = fail_first_chat
        self.chat_calls = 0

    async def get_dialogs(self, limit=100):
        assert limit <= 300
        yield _FakeDialog(_FakeChat(-1001, "شوف و اجمع", "shouf_wajma"), _FakeMessage(11, "مرحباً"))

    async def get_chat_history(self, chat_id, limit=60):
        assert chat_id == -1001
        yield _FakeMessage(12, "اضغط لتبدأ الجمع")

    async def get_chat(self, chat_id):
        self.chat_calls += 1
        if self.fail_first_chat and self.chat_calls == 1:
            raise RuntimeError("PEER_ID_INVALID")
        return _FakeChat(-1001 if isinstance(chat_id, str) else chat_id, "شوف و اجمع", "shouf_wajma")


def test_run_inspect_extracts_dialogs_history_and_keyboard():
    personal = _FakePersonal()
    dialogs = asyncio.run(pyrogram_client._run_inspect(personal, {"op": "dialogs", "limit": 50}))
    assert dialogs["items"][0]["title"] == "شوف و اجمع"
    assert dialogs["items"][0]["username"] == "shouf_wajma"
    assert dialogs["items"][0]["last_text"] == "مرحباً"

    history = asyncio.run(pyrogram_client._run_inspect(personal, {"op": "history", "chat_id": -1001, "limit": 10}))
    item = history["items"][0]
    assert item["text"] == "اضغط لتبدأ الجمع"
    buttons = item["keyboard"]["inline_keyboard"][0]
    assert buttons[0] == {"text": "🎁 اجمع", "callback_data": "collect", "url": None}
    assert buttons[1]["url"] == "https://t.me/x"

    info = asyncio.run(pyrogram_client._run_inspect(personal, {"op": "chat", "chat_id": "shouf_wajma"}))
    assert info["items"][0]["description"] == "وصف الروبوت"

    cold = _FakePersonal(fail_first_chat=True)
    warmed = asyncio.run(pyrogram_client._run_inspect(cold, {"op": "history", "chat_id": "shouf_wajma", "limit": 10}))
    assert warmed["items"][0]["text"] == "اضغط لتبدأ الجمع"
    assert cold.chat_calls == 2


def test_send_action_and_validation(tmp_path, monkeypatch):
    captured = {}

    def fake_add_command(message_id, source, action, payload=None):
        captured.update({"source": source, "action": action, "payload": payload})
        return 4322

    monkeypatch.setattr(store, "add_command", fake_add_command)
    monkeypatch.setattr(store, "get_command", lambda cid: {
        "id": cid, "action": "inspect", "status": "done", "result": "inspect:send items=1"
    })
    monkeypatch.setattr(dashboard, "INSPECT_DIR", tmp_path)
    (tmp_path / "4322.json").write_text(
        json.dumps({"op": "send", "items": [{"id": 9, "text": "الرصيد"}]}, ensure_ascii=False),
        encoding="utf-8",
    )

    response = client.post("/api/inspect", json={"op": "send", "chat_id": 8815481315, "text": "الرصيد", "wait": 50})
    assert response.status_code == 200
    assert captured["payload"]["op"] == "send"
    assert captured["payload"]["text"] == "الرصيد"
    assert captured["payload"]["wait"] == 20
    assert client.get("/api/inspect/4322").json()["data"]["items"][0]["text"] == "الرصيد"

    assert client.post("/api/inspect", json={"op": "send", "chat_id": 1, "text": "   "}).status_code == 400


def test_run_inspect_send_sends_text_and_returns_recent_messages():
    class _Sent:
        id = 77

    class _SendingPersonal(_FakePersonal):
        def __init__(self):
            super().__init__()
            self.sent = []

        async def send_message(self, chat_id, text):
            self.sent.append((chat_id, text))
            return _Sent()

    personal = _SendingPersonal()
    result = asyncio.run(
        pyrogram_client._run_inspect(
            personal, {"op": "send", "chat_id": "shouf_wajma", "text": "المهام", "wait": 0}
        )
    )
    assert personal.sent == [(-1001, "المهام")]
    assert result["sent_id"] == 77
    assert result["items"][0]["text"] == "اضغط لتبدأ الجمع"


def test_run_inspect_handles_raw_string_reply_keyboard_buttons():
    class _RawMarkup:
        keyboard = [["📱 شاهد الفيديوهات", "🎁 المهام"], ["👥 الدعوة"]]

    message = _FakeMessage(20, "القائمة")
    message.reply_markup = _RawMarkup()
    info = pyrogram_client._message_info(message)
    assert info["keyboard"]["keyboard"] == [
        [{"text": "📱 شاهد الفيديوهات"}, {"text": "🎁 المهام"}],
        [{"text": "👥 الدعوة"}],
    ]
