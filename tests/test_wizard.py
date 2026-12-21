"""اختبار تدفق التسجيل: كل مرحلة تُخفي ما قبلها، وزر الرجوع يعمل."""

import asyncio

import pytest

import bot_adapter
import store


class FakeMessage:
    def __init__(self, text: str = "", message_id: int = 999) -> None:
        self.text = text
        self.message_id = message_id
        self.id = message_id
        self.caption = None
        self.replies: list[str] = []
        self.edits: list[str] = []
        self.keyboards: list[object] = []

    async def reply_text(self, text: str, **kwargs):
        self.replies.append(text)
        self.keyboards.append(kwargs.get("reply_markup"))
        return FakeMessage(text, message_id=self.message_id + 1)

    async def edit_message_text(self, text: str, **kwargs):
        self.edits.append(text)
        self.keyboards.append(kwargs.get("reply_markup"))
        return self

    async def edit_message_caption(self, text: str, **kwargs):
        self.edits.append(text)
        self.keyboards.append(kwargs.get("reply_markup"))
        return self


class FakeUser:
    def __init__(self, user_id: int = 4242) -> None:
        self.id = user_id
        self.username = "tester"
        self.full_name = "Tester"


class FakeChat:
    def __init__(self, chat_id: int = 4242) -> None:
        self.id = chat_id


class FakeBot:
    username = "test_bot"


class FakeBotApi:
    """بديل context.bot لتسجيل عمليات تحرير رسالة المعالج."""

    def __init__(self) -> None:
        self.edits: list[tuple[int, str]] = []
        self.keyboards: list[object] = []
        self.username = "test_bot"

    async def edit_message_text(self, chat_id, message_id, text, reply_markup=None, **kwargs):
        self.edits.append((message_id, text))
        self.keyboards.append(reply_markup)
        return FakeMessage(text, message_id=message_id)


class FakeCallbackQuery:
    def __init__(self, data: str, message: FakeMessage) -> None:
        self.data = data
        self.message = message
        self.from_user = FakeUser()
        self.answered = False
        self.answer_url = None

    async def answer(self, url=None, cache_time=None):
        self.answered = True
        self.answer_url = url

    async def edit_message_text(self, text: str, **kwargs):
        return await self.message.edit_message_text(text, **kwargs)

    async def edit_message_caption(self, text: str, **kwargs):
        return await self.message.edit_message_caption(text, **kwargs)


class FakeUpdate:
    def __init__(self, message: FakeMessage | None = None, callback: FakeCallbackQuery | None = None):
        self.message = message
        self.callback_query = callback
        self.effective_user = FakeUser()
        self.effective_chat = FakeChat()
        # لا يوجد effective_bot عمداً: على الكود أن يقرأ اسم البوت من context.bot.


class FakeContext:
    def __init__(self, args=None, bot=None):
        self.args = args or []
        self.user_data: dict = {}
        self.bot = bot or FakeBotApi()


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def fresh_user():
    yield
    with store.connect() as connection:
        connection.execute("DELETE FROM users")


def _callback(data: str) -> tuple[FakeUpdate, FakeMessage]:
    message = FakeMessage()
    return FakeUpdate(callback=FakeCallbackQuery(data, message)), message


def test_wizard_uses_one_message_for_every_step():
    """كل مرحلة تُخفي التي قبلها: نفس الرسالة تُحرَّر ولا تُرسَل رسالة جديدة."""
    context = FakeContext()
    update = FakeUpdate(message=FakeMessage())

    assert run(bot_adapter.start(update, context)) == bot_adapter.START
    wizard_message = update.message
    assert "ابدأ" in wizard_message.replies[0]
    wizard_id = context.user_data["wizard_message_id"]
    assert isinstance(wizard_id, int)

    # زر «ابدأ»
    update, _ = _callback("start")
    assert run(bot_adapter.begin(update, context)) == bot_adapter.LANGUAGE
    assert context.bot.edits[-1][0] == wizard_id
    assert "اختر لغتك" in context.bot.edits[-1][1]

    # اختيار اللغة
    update, _ = _callback("lang:ar")
    assert run(bot_adapter.set_language(update, context)) == bot_adapter.WALLET
    assert context.bot.edits[-1][0] == wizard_id
    assert "المحفظة" in context.bot.edits[-1][1]

    # اختيار المحفظة
    update, _ = _callback("wallet:paypal")
    assert run(bot_adapter.choose_wallet(update, context)) == bot_adapter.WALLET_ADDRESS
    assert context.bot.edits[-1][0] == wizard_id
    assert "عنوان المحفظة" in context.bot.edits[-1][1]

    # كتابة العنوان — خطوة نصية، ويجب أن تحرّر الرسالة نفسها لا ترسل رسالة جديدة
    update = FakeUpdate(message=FakeMessage("wallet@example.com"))
    assert run(bot_adapter.save_wallet_address(update, context)) == bot_adapter.TERMS
    assert context.bot.edits[-1][0] == wizard_id
    assert "الشروط" in context.bot.edits[-1][1]
    assert update.message.replies == [], "لا يجب إرسال رسالة جديدة في خطوة العنوان"

    # الموافقة
    update, _ = _callback("agree")
    assert run(bot_adapter.agree(update, context)) == bot_adapter.MENU
    assert context.bot.edits[-1][0] == wizard_id
    assert "حسابك جاهز" in context.bot.edits[-1][1]

    user = store.get_user(4242)
    assert user["consent_at"] is not None
    assert user["wallet_type"] == "paypal"
    assert user["wallet_address"] == "wallet@example.com"


def test_back_button_returns_to_each_previous_step():
    context = FakeContext()
    context.user_data["wizard_message_id"] = 999
    for target, expected_state, marker in (
        ("wallet", bot_adapter.WALLET, "المحفظة"),
        ("address", bot_adapter.WALLET_ADDRESS, "عنوان المحفظة"),
        ("terms", bot_adapter.TERMS, "الشروط"),
        ("language", bot_adapter.LANGUAGE, "اختر لغتك"),
    ):
        update, _ = _callback(f"back:{target}")
        state = run(bot_adapter.go_back(update, context))
        assert state == expected_state
        assert marker in context.bot.edits[-1][1]
        assert update.callback_query.answered


def test_back_to_menu_returns_to_menu():
    context = FakeContext()
    context.user_data["wizard_message_id"] = 999
    update, message = _callback("back:menu")
    assert run(bot_adapter.go_back(update, context)) == bot_adapter.MENU
    assert "حسابك جاهز" in message.edits[0]


def test_cancel_shows_restart_screen():
    context = FakeContext()
    context.user_data["wizard_message_id"] = 999
    update, message = _callback("cancel")
    assert run(bot_adapter.cancel_flow(update, context)) == bot_adapter.START
    labels = [
        button.text
        for row in context.bot.keyboards[-1].inline_keyboard
        for button in row
    ]
    assert any("ابدأ من جديد" in label for label in labels)


def test_language_switch_updates_following_screens():
    """بعد اختيار الإنجليزية تصبح الشاشات التالية إنجليزية."""
    context = FakeContext()
    context.user_data["wizard_message_id"] = 999
    store.register_user(4242, "tester")
    update, _ = _callback("lang:en")
    run(bot_adapter.set_language(update, context))
    assert "Choose the wallet" in context.bot.edits[-1][1]

    update, _ = _callback("wallet:google")
    run(bot_adapter.choose_wallet(update, context))
    assert "wallet address" in context.bot.edits[-1][1]


def test_menu_screens_open_and_return():
    store.register_user(4242, "tester")
    store.complete_onboarding(4242)
    context = FakeContext()

    update, message = _callback("act:balance")
    assert run(bot_adapter.act_balance(update, context)) == bot_adapter.MENU
    assert "رصيدك" in message.edits[0]

    update, message = _callback("act:account")
    assert run(bot_adapter.act_account(update, context)) == bot_adapter.MENU
    assert "حسابي" in message.edits[0]

    update, message = _callback("menu")
    assert run(bot_adapter.open_menu(update, context)) == bot_adapter.MENU
    assert "حسابك جاهز" in message.edits[0]


def test_share_button_opens_a_share_link():
    store.register_user(4242, "tester")
    store.complete_onboarding(4242)
    context = FakeContext()
    update, _ = _callback("share")
    run(bot_adapter.share_link(update, context))
    assert update.callback_query.answered
    assert "t.me/share/url" in update.callback_query.answer_url
