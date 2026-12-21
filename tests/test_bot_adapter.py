"""اختبارات ربط البوت: الترجمة، نقاط الدخول، وقابلية استدعاء المعالجات."""

import string

from telegram.ext import CommandHandler

import bot_adapter
from bot_adapter import T

OWNER_COMMANDS = {"mark", "save", "forward", "delete"}
USER_COMMANDS = {"start", "menu", "balance", "account", "withdraw", "cancel"}


def _fields(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def test_translation_keys_are_identical():
    assert set(T["ar"]) == set(T["en"])


def test_translation_placeholders_are_identical():
    for key in T["ar"]:
        assert _fields(T["ar"][key]) == _fields(T["en"][key]), key


def test_balance_template_accepts_all_fields():
    rendered = T["ar"]["balance_body"].format(
        balance="0.00",
        points=120,
        per_dollar=45,
        minimum="5.00",
        a=0,
        r=0,
        p=0,
        ref=0,
        need=3,
        wallet="paypal",
    )
    assert "الرصيد" in rendered
    assert "45 نقطة = 1$" in rendered


def test_rejected_reason_template_accepts_reason():
    rendered = T["ar"]["rejected_reason"].format(reason="جودة منخفضة")
    assert "جودة منخفضة" in rendered


def test_all_states_are_registered_in_the_conversation():
    """كل حالة ثابتة يجب أن تكون معرّفة في آلة الحالات (وإلا حُذفت المحادثة)."""
    conversation = bot_adapter.build_application().handlers[0][0]
    registered = set(conversation.states)
    for name in (
        "START",
        "LANGUAGE",
        "WALLET",
        "WALLET_ADDRESS",
        "TERMS",
        "MENU",
        "AWAIT_CAPTION",
        "AWAIT_WITHDRAW",
        "CHANGE_WALLET",
        "CHANGE_ADDRESS",
        "ACCESS",
        "GENDER",
    ):
        state = getattr(bot_adapter, name)
        assert state in registered, f"الحالة {name} غير مسجّلة"


def test_every_callback_handler_answers_the_query():
    """كل معالج زر يجب أن يُجيب على الـcallback query (وإلا بقي الزر يدور عند المستخدم)."""
    import inspect
    import re

    from telegram.ext import CallbackQueryHandler

    conversation = bot_adapter.build_application().handlers[0][0]
    handlers = list(conversation.entry_points)
    for state_handlers in conversation.states.values():
        handlers.extend(state_handlers)

    def answers(source: str) -> bool:
        return "answer()" in source or "render(" in source or "render_wizard(" in source

    for handler in handlers:
        if not isinstance(handler, CallbackQueryHandler):
            continue
        source = inspect.getsource(handler.callback)
        if answers(source):
            continue
        # المعالج قد يسلّم العمل لدالة أخرى داخل نفس الملف.
        delegated = False
        for name in re.findall(r"\b(\w+)\(", source):
            function = getattr(bot_adapter, name, None)
            if function and inspect.isfunction(function) and function.__module__ == bot_adapter.__name__:
                if answers(inspect.getsource(function)):
                    delegated = True
                    break
        assert delegated, f"{handler.pattern} لا يجيب على الزر"


def test_every_registered_handler_callback_is_callable():
    """كل معالج أمر يجب أن يكون دالة قابلة للاستدعاء (لا كائن coroutine)."""
    application = bot_adapter.build_application()
    for group in application.handlers.values():
        for handler in group:
            callback = getattr(handler, "callback", None)
            if callback is None:
                continue
            assert callable(callback), f"{type(handler).__name__} غير قابل للاستدعاء"


def test_owner_commands_are_registered():
    application = bot_adapter.build_application()
    registered = set()
    for group in application.handlers.values():
        for handler in group:
            if isinstance(handler, CommandHandler):
                registered |= set(handler.commands)
            # نقاط الدخول داخل المحادثة تسجّل أوامر المستخدم.
            for entry in getattr(handler, "entry_points", []) or []:
                if isinstance(entry, CommandHandler):
                    registered |= set(entry.commands)
    assert OWNER_COMMANDS <= registered
    assert USER_COMMANDS <= registered


def test_user_commands_are_entry_points():
    """أوامر المستخدم تعمل مباشرةً بلا فتح محادثة سابقة."""
    conversation = bot_adapter.build_application().handlers[0][0]
    entry_commands = set()
    for entry in conversation.entry_points:
        entry_commands |= set(entry.commands)
    assert USER_COMMANDS <= entry_commands


def test_menu_state_has_no_duplicate_command_handlers():
    """الأوامر generalize مرة واحدة عبر نقاط الدخول لتفادي تنفيذ مزدوج."""
    conversation = bot_adapter.build_application().handlers[0][0]
    menu_commands = set()
    for handler in conversation.states[bot_adapter.MENU]:
        if isinstance(handler, CommandHandler):
            menu_commands |= set(handler.commands)
    assert menu_commands == set()
