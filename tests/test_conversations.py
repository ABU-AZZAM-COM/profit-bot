"""اختبارات المحادثات المباشرة، الالتقاط الصامت، وتتبّع تسليم الإشعارات."""

import asyncio
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

import bot_adapter
import dashboard
import store

client = TestClient(dashboard.app)


def _user(uid: int = 8201) -> int:
    store.register_user(uid, "chat_user")
    store.complete_onboarding(uid)
    store.set_language(uid, "ar")
    return uid


def _incoming(uid: int, ref: str = "101", text: str = "مرحباً، عندي مشكلة", kind: str = "text") -> str:
    store.touch_user_activity(uid, "chat_user", "Chat User")
    message_id, _ = store.add_incoming_message(
        telegram_id=uid,
        username="chat_user",
        full_name="Chat User",
        chat_id=str(uid),
        kind=kind,
        text=text,
        message_ref=ref,
    )
    return message_id


def test_incoming_message_dedup_and_read_tracking():
    uid = _user(8201)
    first_id = _incoming(uid, "101", "مرحبا")
    second_id, created = store.add_incoming_message(
        telegram_id=uid, chat_id=str(uid), text="مرحبا", message_ref="101"
    )
    assert created is False and second_id == first_id

    items = client.get("/api/conversations").json()["items"]
    row = next(item for item in items if item["telegram_id"] == uid)
    assert row["unread_count"] == 1

    marked = client.post(f"/api/conversations/{uid}/read").json()
    assert marked == {"ok": True, "marked": 1}
    assert store.pending_commands("bot") == [], "القراءة في اللوحة يجب ألا ترسل أي أمر للمستخدم"
    detail = client.get(f"/api/conversations/{uid}").json()
    inbound = [m for m in detail["timeline"] if m["direction"] == "in"]
    assert inbound[0]["status"] == "read"
    assert detail["stats"]["unread_count"] == 0


def test_reply_endpoint_queues_tracked_notification_and_bot_marks_seen():
    uid = _user(8202)
    incoming_id = _incoming(uid, "202", "سؤال مهم")
    response = client.post(
        f"/api/conversations/{uid}/reply",
        json={"text": "أهلاً بك، كيف أساعدك؟", "reply_to_ref": incoming_id},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True and body["reply_to_message_id"] == 202
    notification = store.get_notification(body["notification_id"])
    assert notification["status"] == "queued"
    assert notification["kind"] == "reply"
    assert notification["reply_to_ref"] == incoming_id

    sent = []

    class Bot:
        async def send_message(self, chat_id, text, **kwargs):
            sent.append((chat_id, text, kwargs))
            return SimpleNamespace(message_id=777)

    command = store.pending_commands("bot")[0]
    asyncio.run(bot_adapter._run_command(SimpleNamespace(bot=Bot(), user_data={}), command))
    assert sent and sent[0][0] == uid and sent[0][2].get("reply_to_message_id") == 202
    done = store.get_notification(body["notification_id"])
    assert done["status"] == "sent"
    assert done["sent_at"] and done["seen_at"] is None
    assert done["telegram_message_id"] == 777

    # أول نشاط لاحق للمستخدم يعلّم الإشعار كمشاهَد
    _incoming(uid, "203", "شكراً")
    seen = store.get_notification(body["notification_id"])
    assert seen["seen_at"] is not None

    timeline = client.get(f"/api/conversations/{uid}").json()["timeline"]
    outbound = [m for m in timeline if m["direction"] == "out"]
    assert outbound[0]["status"] == "sent" and outbound[0]["seen_at"]


def test_failed_notification_is_recorded_and_marks_user_blocked():
    uid = _user(8203)
    store.create_notification(uid, "manual", "اختبار")
    # اجلب الإشعار المباشر وأرسل أمر إشعار بفشل
    nid = store.list_notifications(user_id=uid)[0]["id"]
    store.mark_notification_failed(nid, "Forbidden: bot was blocked by the user")
    note = store.get_notification(nid)
    assert note["status"] == "failed"
    assert "blocked" in note["error"]

    class Bot:
        async def send_message(self, chat_id, text, **kwargs):
            raise RuntimeError("Chat not found")

    _queue = store.create_notification(uid, "manual", "رسالة ثانية")
    store.add_command(None, "bot", "notify", {"user_id": uid, "text": "رسالة ثانية", "notification_id": _queue})
    command = store.pending_commands("bot")[0]
    try:
        asyncio.run(bot_adapter._run_command(SimpleNamespace(bot=Bot(), user_data={}), command))
        raise AssertionError("يجب أن يفشل الإرسال")
    except RuntimeError:
        pass
    failed = store.get_notification(_queue)
    assert failed["status"] == "failed"
    assert "Chat not found" in failed["error"]
    assert store.get_user(uid)["blocked_bot"] == 1
    assert "Chat not found" in (store.get_user(uid)["blocked_reason"] or "")
    listed = client.get(f"/api/notifications?user_id={uid}").json()["items"]
    assert any(item["status"] == "failed" for item in listed)


def test_silent_incoming_logger_records_text_photo_and_button_without_reply():
    uid = _user(8204)

    class DummyFile:
        async def download_to_drive(self, target):
            target.write_bytes(b"\x89PNG\r\n\x1a\nfake")

    class Bot:
        def __init__(self):
            self.sent = []

        async def get_file(self, file_id):
            assert file_id == "photo-file-id"
            return DummyFile()

        async def send_message(self, *args, **kwargs):
            self.sent.append((args, kwargs))

    bot = Bot()
    context = SimpleNamespace(bot=bot, user_data={})

    user = SimpleNamespace(
        id=uid, is_bot=False, username="chat_user", first_name="Chat", last_name="User", full_name="Chat User"
    )
    chat = SimpleNamespace(id=uid)

    text_msg = SimpleNamespace(
        text="رسالة عشوائية خارج نطاق العمل", caption=None, chat=chat, message_id=300,
        photo=None, video=None, animation=None, video_note=None, voice=None, audio=None,
        sticker=None, document=None, location=None, contact=None, poll=None, reply_to_message=None,
    )
    text_update = SimpleNamespace(effective_user=user, effective_message=text_msg, message=text_msg)
    asyncio.run(bot_adapter.log_incoming_message(text_update, context))
    assert bot.sent == [], "الالتقاط يجب أن يكون صامتاً تماماً"

    photo_msg = SimpleNamespace(
        text=None, caption="صورة عشوائية", chat=chat, message_id=301,
        photo=[SimpleNamespace(file_id="photo-file-id", file_size=12)],
        video=None, animation=None, video_note=None, voice=None, audio=None,
        sticker=None, document=None, location=None, contact=None, poll=None, reply_to_message=None,
    )
    photo_update = SimpleNamespace(effective_user=user, effective_message=photo_msg, message=photo_msg)

    async def _run_photo():
        await bot_adapter.log_incoming_message(photo_update, context)
        await asyncio.sleep(0.05)

    asyncio.run(_run_photo())
    assert bot.sent == []

    timeline = client.get(f"/api/conversations/{uid}").json()["timeline"]
    kinds = [(item["direction"], item["kind"], item["text"]) for item in timeline]
    assert ("in", "text", "رسالة عشوائية خارج نطاق العمل") in kinds
    photo_items = [item for item in timeline if item["kind"] == "photo"]
    assert photo_items and photo_items[0]["caption"] == "صورة عشوائية"
    assert photo_items[0]["media_path"].startswith("inbox/")

    # ضغطة زر تُسجَّل تلقائياً كمقروءة ولا تزيد عدّاد غير المقروء
    query = SimpleNamespace(
        id="cbq-1", from_user=user, data="act:upload",
        message=SimpleNamespace(chat=chat, message_id=302),
    )
    callback_update = SimpleNamespace(callback_query=query)
    asyncio.run(bot_adapter.log_incoming_callback(callback_update, context))
    timeline = client.get(f"/api/conversations/{uid}").json()["timeline"]
    buttons = [item for item in timeline if item["kind"] == "button"]
    assert buttons and buttons[0]["status"] == "read"
    assert "زر: إرسال صورة" in buttons[0]["text"]

    # الرسالة النصية وحدها بقيت غير مقروءة
    detail = client.get(f"/api/conversations/{uid}").json()
    assert detail["stats"]["unread_count"] == 2


def test_button_press_stores_visible_label_and_normalizes_old_codes():
    uid = _user(8205)
    user = SimpleNamespace(
        id=uid, is_bot=False, username="chat_user", first_name="Chat", last_name="User", full_name="Chat User"
    )
    chat = SimpleNamespace(id=uid)

    class Button:
        def __init__(self, text, callback_data):
            self.text = text
            self.callback_data = callback_data

    markup = SimpleNamespace(
        inline_keyboard=[[Button("💵 أسواق وأشياء", "theme:markets"), Button("↩️ القائمة", "menu")]]
    )
    message = SimpleNamespace(chat=chat, message_id=400, reply_markup=markup)
    query = SimpleNamespace(id="cbq-label", from_user=user, data="theme:markets", message=message)
    asyncio.run(bot_adapter.log_incoming_callback(SimpleNamespace(callback_query=query), SimpleNamespace(bot=None, user_data={})))

    # رسالة قديمة محفوظة بالرمز الداخلي القديم يجب أن تُعرض باسم القسم
    store.add_incoming_message(
        telegram_id=uid, chat_id=str(uid), kind="button", text="زر: theme:markets",
        message_ref="cb:old", auto_read=True,
    )
    timeline = client.get(f"/api/conversations/{uid}").json()["timeline"]
    button_texts = [m["text"] for m in timeline if m["kind"] == "button"]
    assert any("أسواق وأشياء" in text for text in button_texts)
    assert all("theme:markets" not in text for text in button_texts)
    assert store.callback_label("cat:nature_view")
    assert store.callback_label("act:balance") == "رصيدي"


def test_dashboard_page_has_conversations_tab_and_functions():
    page = client.get("/").text
    assert 'data-tab="chats"' in page
    assert "async function renderChats()" in page
    assert "function bubbleHtml(m)" in page
    assert "async function sendChatReply(id)" in page
    assert "رد على هذه الرسالة" in page
    assert "شوهدت" in page and "لم تصل" in page
    assert "كافة تفاصيل المستخدم" in page


def test_application_registers_silent_capture_group():
    app = bot_adapter.build_application()
    assert -1 in app.handlers
    assert len(app.handlers[-1]) >= 2


def test_user_identity_sync_and_users_endpoint(monkeypatch):
    store.register_user(8301, None)
    store.update_user_identity(8301, "ali_user", "Ali Hassan")
    user = store.get_user(8301)
    assert user["username"] == "ali_user"
    assert user["full_name"] == "Ali Hassan"

    store.register_user(8302, None)
    monkeypatch.setattr(
        dashboard,
        "_fetch_telegram_identity",
        lambda uid: ("synced_user", "Synced Name") if uid == 8302 else ("", ""),
    )
    response = client.post("/api/users/sync", json={})
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["checked"] == 1 and payload["updated"] == 1
    synced = store.get_user(8302)
    assert synced["username"] == "synced_user"
    assert synced["full_name"] == "Synced Name"

    items = client.get("/api/users").json()["items"]
    row = next(item for item in items if item["telegram_id"] == 8302)
    assert row["full_name"] == "Synced Name" and row["username"] == "synced_user"

    csv_text = client.get("/api/export/users.csv").text
    assert "full_name" in csv_text.splitlines()[0]
    assert "Synced Name" in csv_text
    page = client.get("/").text
    assert "async function syncUsers(btn)" in page
    assert "تحديث أسماء الحسابات من تيليجرام" in page
