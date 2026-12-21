"""اختبارات أوامر المالك: تتأكد أن المعالج دالة قابلة للاستدعاء ويُنشئ أمراً في الطابور."""

import asyncio
import inspect

import pytest

import bot_adapter
import store

OWNER_ID = 777


class FakeMessage:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def reply_text(self, text: str, **kwargs) -> None:
        self.sent.append(text)


class FakeUser:
    def __init__(self, user_id: int) -> None:
        self.id = user_id


class FakeUpdate:
    def __init__(self, user_id: int) -> None:
        self.effective_user = FakeUser(user_id)
        self.effective_chat = FakeUser(user_id)
        self.message = FakeMessage()


class FakeContext:
    def __init__(self, args: list[str] | None = None) -> None:
        self.args = args or []


@pytest.fixture(autouse=True)
def owner_is_777(monkeypatch):
    monkeypatch.setattr(bot_adapter, "OWNER_IDS", {OWNER_ID})


@pytest.mark.parametrize("action", ["mark", "save", "forward", "delete"])
def test_owner_command_handlers_are_plain_callables(action):
    handler = bot_adapter.simple_command(action)
    assert callable(handler)
    assert inspect.iscoroutinefunction(handler)


@pytest.mark.parametrize("action", ["mark", "save", "forward", "delete"])
def test_owner_command_queues_an_execution_command(action):
    message_id = store.add_message(
        source="user", chat_id="1", text="رسالة", message_ref="9"
    )
    handler = bot_adapter.simple_command(action)
    update = FakeUpdate(OWNER_ID)
    asyncio.run(handler(update, FakeContext([message_id[:8]])))

    queued = store.pending_commands("user")
    assert len(queued) == 1
    assert queued[0]["action"] == action
    assert queued[0]["message_id"] == message_id
    assert update.message.sent, "يجب أن يرد المالك على الأمر"


def test_owner_command_rejects_unknown_message_code():
    handler = bot_adapter.simple_command("mark")
    update = FakeUpdate(OWNER_ID)
    asyncio.run(handler(update, FakeContext(["00000000"])))
    assert store.pending_commands("user") == []
    assert "الرمز غير موجود" in update.message.sent[0]


def test_non_owner_cannot_run_owner_commands():
    handler = bot_adapter.simple_command("mark")
    update = FakeUpdate(OWNER_ID + 1)
    asyncio.run(handler(update, FakeContext(["abc"])))
    assert store.pending_commands("user") == []
    assert "للمالك فقط" in update.message.sent[0]
