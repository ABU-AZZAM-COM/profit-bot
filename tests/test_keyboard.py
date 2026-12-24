"""اختبارات لوحة الأوامر السريعة: وصول بنقرة واحدة، وتنظيف المحادثة بعد كل ضغطة."""

import asyncio
from types import SimpleNamespace

import pytest
from telegram.ext import MessageHandler

import bot_adapter
import store
import ui


class Chat:
    """محادثة وهمية: تحفظ رسائل البوت فقط، وتسجّل ما حُذف."""

    def __init__(self) -> None:
        self.messages: dict[int, str] = {}
        self.next_id = 100
        self.deleted: list[int] = []

    def new_id(self) -> int:
        self.next_id += 1
        return self.next_id

    def add(self, message_id: int, text: str) -> None:
        self.messages[message_id] = text

    def delete(self, message_id: int) -> None:
        self.deleted.append(message_id)
        self.messages.pop(message_id, None)

    def visible(self) -> list[str]:
        return list(self.messages.values())


class FakeMessage:
    def __init__(self, chat: Chat, text: str = "", message_id: int | None = None, bot: bool = True):
        self.chat = chat
        self.text = text
        self.caption = None
        self.message_id = message_id if message_id is not None else chat.new_id()
        if bot:
            chat.add(self.message_id, text)

    async def reply_text(self, text: str, **kwargs):
        return FakeMessage(self.chat, text)

    async def reply_photo(self, **kwargs):
        return FakeMessage(self.chat, kwargs.get("caption") or "")

    async def edit_message_text(self, text: str, **kwargs):
        self.chat.add(self.message_id, text)
        self.text = text
        return self

    async def edit_message_caption(self, text: str, **kwargs):
        self.chat.add(self.message_id, text)
        self.caption = text
        return self


class FakeBotApi:
    def __init__(self, chat: Chat) -> None:
        self.chat = chat
        self.username = "test_bot"
        self.sent_messages: list[str] = []

    async def send_message(self, chat_id, text, reply_markup=None, **kwargs):
        self.sent_messages.append(text)
        return FakeMessage(self.chat, text)

    async def send_photo(self, chat_id, photo=None, caption=None, reply_markup=None, **kwargs):
        return FakeMessage(self.chat, caption or "")

    async def edit_message_text(self, chat_id, message_id, text, reply_markup=None, **kwargs):
        self.chat.add(message_id, text)
        return FakeMessage(self.chat, text, message_id)

    async def delete_message(self, chat_id, message_id):
        self.chat.delete(message_id)


class FakeContext:
    def __init__(self, chat: Chat) -> None:
        self.args: list[str] = []
        self.user_data: dict = {}
        self.bot = FakeBotApi(chat)


class FakeUpdate:
    def __init__(self, chat: Chat, message: FakeMessage | None = None, callback=None):
        self.message = message
        self.callback_query = callback
        self.effective_user = SimpleNamespace(id=4242, username="tester", full_name="Tester")
        self.effective_chat = SimpleNamespace(id=4242)


def run(coro):
    return asyncio.run(coro)


def register_user() -> None:
    """مستخدم مسجّل ومصرّح له (Finished onboarding + access code)."""
    store.register_user(4242, "tester")
    store.set_language(4242, "ar")
    store.add_access_code("#TESTKEY", "اختبار", max_uses=0)
    store.redeem_access_code("#TESTKEY", 4242)
    store.complete_onboarding(4242)


def press(label: str, chat: Chat, context: FakeContext):
    """يضغط زراً من لوحة الأوامر السريعة كما لو أرسله المستخدم."""
    update = FakeUpdate(chat, message=FakeMessage(chat, label, bot=False))
    return run(bot_adapter.handle_keyboard(update, context))


# --------------------------------------------------------------- بنية اللوحة


def test_quick_keyboard_covers_every_main_action():
    keyboard = ui.main_keyboard("ar")
    labels = [button.text for row in keyboard.keyboard for button in row]
    actions = {ui.keyboard_action(label, "ar") for label in labels}
    assert actions == {"menu", "balance", "upload", "caption", "account", "withdraw", "help"}


def test_quick_keyboard_labels_follow_the_language():
    arabic = [button.text for row in ui.main_keyboard("ar").keyboard for button in row]
    english = [button.text for row in ui.main_keyboard("en").keyboard for button in row]
    assert arabic != english
    for label in english:
        assert ui.keyboard_action(label, "en") is not None
    for label in arabic:
        assert ui.keyboard_action(label, "ar") is not None


def test_every_inline_menu_action_has_a_quick_button():
    """كل زر في القائمة الرئيسية متاح أيضاً في لوحة الكتابة."""
    _, keyboard = ui.menu_screen("ar")
    inline = {button.callback_data for row in keyboard.inline_keyboard for button in row}
    quick = set(ui.keyboard_actions())
    for data in inline:
        if data.startswith("act:"):
            assert data.split(":", 1)[1] in quick, data


def test_keyboard_handler_is_first_in_every_state():
    """معالج اللوحة يسبق أي معالج نصي حتى لا يُفسّر ضغط الزر كإجابة أخرى."""
    conversation = bot_adapter.build_application().handlers[0][0]
    for state, handlers in conversation.states.items():
        first = handlers[0]
        assert isinstance(first, MessageHandler), state
        assert first.callback is bot_adapter.handle_keyboard, state


def test_keyboard_filter_matches_only_keyboard_labels():
    keyboard_filter = bot_adapter.KeyboardButton()
    assert keyboard_filter.filter(SimpleNamespace(text="🏠 القائمة"))
    assert keyboard_filter.filter(SimpleNamespace(text="💰 رصيدي"))
    assert not keyboard_filter.filter(SimpleNamespace(text="وصف جميل لمنظر طبيعي"))
    assert not keyboard_filter.filter(SimpleNamespace(text=""))


# --------------------------------------------------------------- التسلسل والتنظيف


def test_quick_button_clears_previous_messages():
    register_user()
    chat = Chat()
    context = FakeContext(chat)
    old = FakeMessage(chat, "شاشة قديمة")
    store.set_chat_state(4242, {"keyboard_signature": "keyboard:ar"})
    update = FakeUpdate(chat, message=FakeMessage(chat, "نص", bot=False))
    bot_adapter.track_message(update, context, old.message_id)

    state = press("🏠 القائمة", chat, context)

    assert state == bot_adapter.MENU
    assert old.message_id in chat.deleted
    assert len(chat.visible()) == 1
    assert "حسابك جاهز" in chat.visible()[0]


def test_consecutive_quick_buttons_keep_one_screen():
    register_user()
    chat = Chat()
    context = FakeContext(chat)
    store.set_chat_state(4242, {"keyboard_signature": "keyboard:ar"})

    press("💰 رصيدي", chat, context)
    press("👤 حسابي", chat, context)
    press("🏠 القائمة", chat, context)

    assert len(chat.visible()) == 1
    assert "حسابك جاهز" in chat.visible()[0]


def test_quick_button_cancels_a_pending_step():
    """ضغطة زر تلغي أي خطوة نصية معلّقة حتى لا يُفسّر النص التالي خطأً."""
    register_user()
    chat = Chat()
    context = FakeContext(chat)
    store.set_chat_state(4242, {"keyboard_signature": "keyboard:ar"})
    context.user_data["caption_stock_id"] = 7
    context.user_data["withdraw_amount"] = 500

    press("💰 رصيدي", chat, context)

    assert "caption_stock_id" not in context.user_data
    assert "withdraw_amount" not in context.user_data
    assert "الرصيد" in chat.visible()[-1]


def test_quick_button_is_ignored_before_registration():
    """قبل اكتمال التسجيل لا تفتح اللوحة شيئاً وتبقى الخطوة كما هي."""
    chat = Chat()
    context = FakeContext(chat)

    result = press("🏠 القائمة", chat, context)

    assert result is None
    assert chat.visible() == []


@pytest.mark.parametrize(
    "label,expected",
    [
        ("🏠 القائمة", "حسابك جاهز"),
        ("💰 رصيدي", "رصيدك"),
        ("👤 حسابي", "حسابي"),
        ("❓ مساعدة", "كيف تستخدم البوت"),
        ("🏦 سحب", "سحب"),
        ("⬆️ إرسال صورة", "من هو الشخص في الصورة"),
    ],
)
def test_each_quick_button_opens_its_own_screen(label, expected):
    register_user()
    chat = Chat()
    context = FakeContext(chat)
    store.set_chat_state(4242, {"keyboard_signature": "keyboard:ar"})

    press(label, chat, context)

    assert len(chat.visible()) == 1
    assert expected in chat.visible()[0]


def test_quick_keyboard_is_sent_once_after_registration():
    register_user()
    chat = Chat()
    context = FakeContext(chat)
    update = FakeUpdate(chat, message=FakeMessage(chat, "/start", bot=False))

    run(bot_adapter.start(update, context))
    assert len(context.bot.sent_messages) == 1  # إعلان اللوحة السريعة مرة واحدة
    assert len(chat.visible()) == 2  # القائمة + إعلان اللوحة

    run(bot_adapter.start(update, context))
    assert len(context.bot.sent_messages) == 1  # لم تُرسل مرة ثانية
    assert len(chat.visible()) == 2  # الشاشة الجديدة + إعلان اللوحة


def test_the_keyboard_message_is_never_deleted():
    """رسالة اللوحة تبقى دائماً، وإلا اختفت الأزرار من أسفل المحادثة."""
    register_user()
    chat = Chat()
    context = FakeContext(chat)
    update = FakeUpdate(chat, message=FakeMessage(chat, "/start", bot=False))

    run(bot_adapter.start(update, context))
    anchor = store.get_chat_state(4242).get("keyboard")
    assert anchor

    press("💰 رصيدي", chat, context)

    assert anchor not in chat.deleted
    assert anchor in chat.messages


def test_notice_is_merged_into_a_single_screen():
    """الإشعار يُدمج في الشاشة بدل رسالة منفصلة، فتبقى المحادثة نظيفة."""
    register_user()
    chat = Chat()
    context = FakeContext(chat)
    update = FakeUpdate(chat, message=FakeMessage(chat, "نص", bot=False))

    bot_adapter.set_notice(context, "✅ تم الاستلام")
    run(bot_adapter.render(update, context, ui.menu_screen("ar")))

    assert len(chat.visible()) == 1
    assert "✅ تم الاستلام" in chat.visible()[0]
    assert "حسابك جاهز" in chat.visible()[0]


def test_tracked_messages_are_cleared_on_the_next_screen():
    register_user()
    chat = Chat()
    context = FakeContext(chat)
    update = FakeUpdate(chat, message=FakeMessage(chat, "نص", bot=False))
    first = FakeMessage(chat, "الشاشة الأولى")
    bot_adapter.track_message(update, context, first.message_id)

    run(bot_adapter.render(update, context, ui.menu_screen("ar")))

    assert first.message_id in chat.deleted
    assert len(chat.visible()) == 1


def test_press_deletes_user_button_message_previous_screens_and_notifications():
    """بعد الضغط: يبقى فقط العمل الحالي + رسالة لوحة الأزرار السريعة."""
    register_user()
    chat = Chat()
    context = FakeContext(chat)
    store.set_chat_state(4242, {"keyboard_signature": "keyboard:ar"})
    # رسالة لوحة الأزرار السريعة (لا يجب حذفها أبداً)
    keyboard_msg = FakeMessage(chat, "لوحة الأزرار")
    store.set_chat_state(
        4242, {"keyboard_signature": "keyboard:ar", "keyboard": keyboard_msg.message_id}
    )
    old_screen = FakeMessage(chat, "شاشة قديمة")
    old_notice = FakeMessage(chat, "إشعار قديم من الإدارة")
    old_user_message = chat.new_id()  # رسالة مستخدم سابقة (نص/أمر)
    current_user_button = chat.new_id()  # رسالة ضغط الزر السريع الحالية

    state = store.get_chat_state(4242)
    state["messages"] = [old_screen.message_id, old_user_message]
    store.set_chat_state(4242, state)
    bot_adapter.remember_chat_message(4242, old_notice.message_id)

    update = FakeUpdate(
        chat,
        message=FakeMessage(chat, "💰 رصيدي", message_id=current_user_button, bot=False),
    )
    assert run(bot_adapter.handle_keyboard(update, context)) == bot_adapter.MENU

    visible = chat.visible()
    assert len(visible) == 2, "الشاشة الحالية + رسالة لوحة الأزرار فقط"
    assert any("رصيدك" in text for text in visible)
    assert keyboard_msg.message_id in chat.messages
    for mid in (old_screen.message_id, old_notice.message_id, old_user_message, current_user_button):
        assert mid in chat.deleted, f"يجب حذف الرسالة {mid}"
    assert "الرصيد" not in chat.visible()


def test_callback_press_cleans_everything_except_current_screen_and_keyboard():
    """الضغط على زر داخلي يحذف الرسائل الأخرى ورسائل المستخدم ويُبقي الشاشة الحالية."""
    register_user()
    chat = Chat()
    context = FakeContext(chat)
    keyboard_msg = FakeMessage(chat, "لوحة الأزرار")
    store.set_chat_state(
        4242, {"keyboard_signature": "keyboard:ar", "keyboard": keyboard_msg.message_id}
    )
    old_screen = FakeMessage(chat, "شاشة سابقة")
    current_screen = FakeMessage(chat, "الشاشة الحالية")
    old_user_photo = chat.new_id()

    state = store.get_chat_state(4242)
    state["messages"] = [old_screen.message_id, old_user_photo]
    store.set_chat_state(4242, state)

    class QueryMessage(FakeMessage):
        async def edit_message_text(self, text, **kwargs):
            chat.add(self.message_id, text)
            return self

    class Callback:
        data = "act:balance"
        answered = False
        message = None

        async def answer(self, *args, **kwargs):
            self.answered = True

        async def edit_message_text(self, text, **kwargs):
            return await self.message.edit_message_text(text, **kwargs)

    callback = Callback()
    callback.message = QueryMessage(chat, "الشاشة الحالية", message_id=current_screen.message_id)

    update = FakeUpdate(chat, message=None, callback=callback)

    async def _run():
        await bot_adapter.act_balance(update, context)

    run(_run())

    assert old_screen.message_id in chat.deleted
    assert old_user_photo in chat.deleted
    assert current_screen.message_id in chat.messages
    assert keyboard_msg.message_id in chat.messages
    assert len(chat.visible()) == 2

