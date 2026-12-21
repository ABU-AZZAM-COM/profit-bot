"""اختبارات أكواد الدخول: التخزين والتحقق والبوابة في البوت."""

import asyncio

import pytest

import bot_adapter
import store

from test_wizard import FakeContext, FakeMessage, FakeUpdate


def test_code_normalization():
    assert store.normalize_code("#SF5124") == "#SF5124"
    assert store.normalize_code("sf5124") == "#SF5124"
    assert store.normalize_code(" # sf 5124 ") == "#SF5124"
    assert store.normalize_code("") == ""


def test_add_and_list_codes():
    store.add_access_code("#SF5124", "المالك", max_uses=0)
    store.add_access_code("#AA1111", "مستخدم أول", max_uses=1)
    codes = {item["code"]: item for item in store.list_access_codes()}
    assert "#SF5124" in codes
    assert codes["#SF5124"]["label"] == "المالك"
    assert codes["#SF5124"]["max_uses"] == 0
    assert codes["#AA1111"]["max_uses"] == 1


def test_redeem_valid_code_links_the_user():
    store.add_access_code("#SF5124", "المالك", max_uses=0)
    ok, reason = store.redeem_access_code("#sf5124", 4242)
    assert ok and reason == ""
    assert store.is_authorized(4242)
    item = store.get_access_code("#SF5124")
    assert item["uses"] == 1
    assert item["telegram_id"] == 4242


def test_redeem_unknown_code_is_rejected():
    ok, reason = store.redeem_access_code("#ZZ9999", 4242)
    assert not ok
    assert reason == "unknown"
    assert not store.is_authorized(4242)


def test_redeem_exhausted_code_is_rejected():
    store.add_access_code("#AA1111", "مستخدم واحد", max_uses=1)
    assert store.redeem_access_code("#AA1111", 4242)[0] is True
    ok, reason = store.redeem_access_code("#AA1111", 4343)
    assert not ok
    assert reason == "exhausted"


def test_disabled_code_is_rejected():
    store.add_access_code("#BB2222", "موقوف", max_uses=0)
    store.set_access_code_active("#BB2222", False)
    ok, reason = store.redeem_access_code("#BB2222", 4242)
    assert not ok
    assert reason == "disabled"


def test_delete_code():
    store.add_access_code("#CC3333", "مؤقت", max_uses=1)
    assert store.delete_access_code("#CC3333") is True
    assert store.get_access_code("#CC3333") is None


def test_bot_asks_for_the_code_and_rejects_wrong_one():
    """البوت لا يعمل بدون رمز صالح."""
    context = FakeContext()
    update = FakeUpdate(message=FakeMessage())
    run = asyncio.run

    assert run(bot_adapter.start(update, context)) == bot_adapter.START
    assert run(bot_adapter.begin(update, context)) == bot_adapter.ACCESS
    assert "كود الدخول" in context.bot.edits[-1][1]

    update = FakeUpdate(message=FakeMessage("#ZZ9999"))
    assert run(bot_adapter.on_access_code(update, context)) == bot_adapter.ACCESS
    assert "❌" in update.message.replies[0]
    assert not store.is_authorized(4242)


def test_bot_accepts_the_right_code():
    store.add_access_code("#SF5124", "المالك", max_uses=0)
    context = FakeContext()
    update = FakeUpdate(message=FakeMessage())
    asyncio.run(bot_adapter.start(update, context))
    asyncio.run(bot_adapter.begin(update, context))
    assert context.bot.edits[-1][1].startswith("🔑")

    update = FakeUpdate(message=FakeMessage("#SF5124"))
    assert asyncio.run(bot_adapter.on_access_code(update, context)) == bot_adapter.LANGUAGE
    assert "اختر لغتك" in context.bot.edits[-1][1]
    assert store.is_authorized(4242)


def test_bot_locks_after_too_many_attempts():
    context = FakeContext()
    update = FakeUpdate(message=FakeMessage())
    asyncio.run(bot_adapter.start(update, context))
    asyncio.run(bot_adapter.begin(update, context))

    for _ in range(bot_adapter.MAX_ACCESS_ATTEMPTS):
        update = FakeUpdate(message=FakeMessage("#ZZ9999"))
        asyncio.run(bot_adapter.on_access_code(update, context))

    update = FakeUpdate(message=FakeMessage("#SF5124"))
    asyncio.run(bot_adapter.on_access_code(update, context))
    assert "تجاوزت عدد المحاولات" in update.message.replies[0]


def test_authorized_user_skips_the_code_screen():
    store.add_access_code("#SF5124", "المالك", max_uses=0)
    store.redeem_access_code("#SF5124", 4242)
    context = FakeContext()
    update = FakeUpdate(message=FakeMessage())
    asyncio.run(bot_adapter.start(update, context))
    assert asyncio.run(bot_adapter.begin(update, context)) == bot_adapter.LANGUAGE
    assert "اختر لغتك" in context.bot.edits[-1][1]
