"""اختبارات أنواع الصور والنظام الجديد بالنقاط."""

import asyncio

import pytest

import bot_adapter
import scoring
import store

from test_wizard import FakeContext, FakeMessage, FakeUpdate, _callback


def test_default_categories_are_seeded():
    categories = {c["key"]: c for c in store.list_categories()}
    assert categories["nature_view"]["points_min"] == 1
    assert categories["nature_view"]["points_max"] == 3
    assert categories["market"]["points_min"] == 1
    assert categories["market"]["points_max"] == 2
    assert categories["women"]["points_max"] == 2
    assert categories["man"]["points_max"] == 1
    assert categories["car"]["points_max"] == 1
    assert categories["traffic_sign"]["points_max"] == 2
    assert categories["mountain"]["points_max"] == 3


def test_person_categories_are_gender_scoped_with_low_points():
    """أنواع الشخص: تُخصّص للذكر أو الأنثى ونقاطها منخفضة."""
    categories = {c["key"]: c for c in store.list_categories()}
    assert categories["man"]["gender"] == "male"
    assert categories["women"]["gender"] == "female"
    assert categories["man"]["points_max"] <= 2
    assert categories["women"]["points_max"] <= 2

    male = {c["key"] for c in store.list_categories_by_theme("people", gender="male")}
    female = {c["key"] for c in store.list_categories_by_theme("people", gender="female")}
    assert "man" in male and "women" not in male
    assert "women" in female and "man" not in female


def test_explicit_categories_have_their_own_points():
    categories = {c["key"]: c for c in store.list_categories()}
    assert categories["adult_lingerie"]["points_max"] == 3
    assert categories["adult_nude"]["points_max"] == 5
    assert categories["adult_noface"]["points_max"] == 5
    assert categories["adult_rear"]["points_max"] == 5
    assert categories["adult_chest"]["points_max"] == 8


def test_themes_group_related_types():
    """المستوى الأول: مجموعات تجمع الأنواع المتقاربة."""
    themes = {t["key"]: t for t in store.list_themes()}
    assert set(themes) == {"nature", "markets", "people", "adult"}
    assert themes["nature"]["count"] >= 3
    assert themes["markets"]["count"] >= 3
    assert themes["people"]["count"] >= 2
    assert themes["adult"]["count"] >= 5
    assert themes["nature"]["title"] == "طبيعة ومناظر"
    assert themes["adult"]["points_min"] == 3
    assert themes["adult"]["points_max"] == 8


def test_categories_belong_to_a_theme():
    for category in store.list_categories():
        assert category["theme_key"]
        assert category["theme_title"]
    nature = store.list_categories_by_theme("nature")
    assert {c["key"] for c in nature} >= {"nature_view", "mountain"}


def test_points_to_cents_uses_forty_five_points_per_dollar():
    assert store.points_to_cents(45) == 100
    assert store.points_to_cents(90) == 200
    assert store.points_to_cents(225) == 500
    assert store.points_to_cents(9) == 20
    assert store.points_to_cents(1) == 2


def test_scoring_follows_the_resolution(tmp_path):
    from PIL import Image

    high = tmp_path / "high.jpg"
    Image.new("RGB", (2400, 1600), "red").save(high)
    mid = tmp_path / "mid.jpg"
    Image.new("RGB", (1400, 900), "red").save(mid)
    low = tmp_path / "low.jpg"
    Image.new("RGB", (400, 300), "red").save(low)

    assert scoring.score_points(high, 1, 3) == 3
    assert scoring.score_points(mid, 1, 3) == 2
    assert scoring.score_points(low, 1, 3) == 1
    assert scoring.score_points(low, 8, 8) == 8


def test_task_stores_category_and_points():
    task_id = store.create_task(user_id=4242, kind="upload", category="nature_view", points=45)
    task = store.get_task(task_id)
    assert task["category"] == "nature_view"
    assert task["points"] == 45
    assert task["reward_cents"] == 100


def test_daily_usage_counts_tasks_of_the_category():
    store.create_task(user_id=4242, kind="upload", category="nature", points=1)
    store.create_task(user_id=4242, kind="upload", category="nature", points=1)
    store.create_task(user_id=4242, kind="upload", category="car", points=1)
    assert store.daily_category_usage(4242, "nature") == 2
    assert store.daily_category_usage(4242, "car") == 1
    assert store.daily_category_usage(4242, "mountain") == 0


def test_upsert_toggle_and_delete_category():
    created = store.upsert_category(
        "street", "شارع", "Street", "🏙️", "مدينة", 2, 4, daily_limit=5
    )
    assert created["key"] == "street"
    assert created["daily_limit"] == 5
    assert store.get_category("street")["points_max"] == 4

    store.set_category_active("street", False)
    assert store.get_category("street")["active"] == 0

    assert store.delete_category("street") is True
    assert store.get_category("street") is None


def test_bot_asks_for_the_gender_first():
    """قبل كل شيء: يُحدَّد نوع الشخص، ثم تظهر المجموعات المناسبة له."""
    context = FakeContext()
    update, message = _callback("act:upload")
    assert asyncio.run(bot_adapter.act_upload(update, context)) == bot_adapter.GENDER
    body = message.edits[0]
    assert "من هو الشخص" in body
    labels = [
        button.text
        for row in message.keyboards[0].inline_keyboard
        for button in row
    ]
    assert any("رجل" in label for label in labels)
    assert any("أنثى" in label for label in labels)


def test_bot_shows_the_theme_picker_after_the_gender():
    context = FakeContext()
    store.register_user(4242, "tester")
    store.set_gender(4242, "male")
    update, message = _callback("act:upload")
    assert asyncio.run(bot_adapter.act_upload(update, context)) == bot_adapter.MENU
    body = message.edits[0]
    assert "اختر نوع الصورة" in body
    labels = [
        button.text
        for row in message.keyboards[0].inline_keyboard
        for button in row
    ]
    assert any("طبيعة ومناظر" in label for label in labels)
    assert any("أسواق وأشياء" in label for label in labels)
    # قسم صور جريئة يخصّ الإناث فلا يظهر للذكور.
    assert not any("صور جريئة" in label for label in labels)
    # لا يظهر نوع مفرد في المستوى الأول.
    assert not any("منظر طبيعي" in label for label in labels)


def test_female_user_sees_the_explicit_group():
    context = FakeContext()
    store.register_user(4242, "tester")
    store.set_gender(4242, "female")
    update, message = _callback("act:upload")
    asyncio.run(bot_adapter.act_upload(update, context))
    labels = [
        button.text
        for row in message.keyboards[0].inline_keyboard
        for button in row
    ]
    assert any("صور جريئة" in label for label in labels)


def test_same_type_cannot_be_sent_twice_within_24_hours():
    """نوع واحد فقط كل 24 ساعة (عدا صور جريئة للإناث)."""
    store.register_user(4242, "tester")
    store.set_gender(4242, "male")
    store.create_task(user_id=4242, kind="upload", category="car", points=1)

    context = FakeContext()
    update, message = _callback("cat:car")
    asyncio.run(bot_adapter.pick_category(update, context))
    assert "category" not in context.user_data
    assert "مسبقاً" in update.callback_query.message.replies[0]


def test_explicit_types_are_not_blocked():
    """صور جريئة للإناث: تقبل كل الصور في أي وقت دون تكرار التحذير."""
    store.register_user(4242, "tester")
    store.set_gender(4242, "female")
    store.create_task(user_id=4242, kind="upload", category="adult_chest", points=8)

    context = FakeContext()
    update, message = _callback("cat:adult_chest")
    asyncio.run(bot_adapter.pick_category(update, context))
    assert context.user_data.get("category") == "adult_chest"


def test_photo_requires_a_description():
    """الصورة بلا وصف لا تُحتسب — يطلب البوت وصفاً قصيراً."""
    store.register_user(4242, "tester")
    store.complete_onboarding(4242)
    context = FakeContext()
    context.user_data["category"] = "car"
    context.user_data["pending_photo"] = {
        "path": "x.jpg",
        "file_id": "f1",
        "category": "car",
        "points": 1,
        "score": 90,
        "note": "",
        "hash": "abc",
        "passed": True,
    }
    update = FakeUpdate(message=FakeMessage("قصير"))
    assert asyncio.run(bot_adapter.save_description(update, context)) == bot_adapter.AWAIT_DESCRIPTION
    assert store.list_tasks(limit=10) == []

    update = FakeUpdate(message=FakeMessage("سيارة حمراء في شارع مزدحم"))
    asyncio.run(bot_adapter.save_description(update, context))
    tasks = store.list_tasks(limit=10)
    assert len(tasks) == 1
    assert tasks[0]["description"] == "سيارة حمراء في شارع مزدحم"
    assert tasks[0]["category"] == "car"
    assert tasks[0]["points"] == 1


def test_bot_opens_the_types_of_a_theme():
    context = FakeContext()
    update, message = _callback("theme:nature")
    assert asyncio.run(bot_adapter.pick_theme(update, context)) == bot_adapter.MENU
    labels = [
        button.text
        for row in message.keyboards[0].inline_keyboard
        for button in row
    ]
    assert any("منظر طبيعي" in label for label in labels)
    assert any("جبل" in label for label in labels)
    assert any("نقطة" in label for label in labels)


def test_bot_picks_a_category_and_asks_for_the_photo():
    context = FakeContext()
    update, message = _callback("cat:nature_view")
    assert asyncio.run(bot_adapter.pick_category(update, context)) == bot_adapter.MENU
    assert "منظر طبيعي" in message.edits[0]
    assert context.user_data["category"] == "nature_view"


def test_bot_blocks_the_daily_limit():
    store.upsert_category("nature_view", "منظر طبيعي", "Nature view", "🌿", "طبيعة ومناظر", 1, 3, daily_limit=1)
    store.create_task(user_id=4242, kind="upload", category="nature_view", points=1)
    context = FakeContext()
    update, _ = _callback("cat:nature_view")
    asyncio.run(bot_adapter.pick_category(update, context))
    assert "category" not in context.user_data
    assert "الحد اليومي" in update.callback_query.message.replies[0]


def test_account_screen_shows_address_and_points():
    store.register_user(4242, "tester")
    store.set_wallet(4242, "shamcash", "67a498f1c6af4bc88c483a91132f22db")
    store.create_task(user_id=4242, kind="upload", category="nature", points=3)
    context = FakeContext()
    update, message = _callback("act:account")
    asyncio.run(bot_adapter.act_account(update, context))
    body = message.edits[0]
    assert "67a498f1c6af4bc88c483a91132f22db" in body
    assert "45 نقطة = 1$" in body
    assert "5.00$" in body
    # النقاط الإجمالية للمستخدم تظهر (وليس نقاط آخر مهمة).
    assert "0 نقطة" in body


def test_balance_screen_shows_the_rate():
    store.register_user(4242, "tester")
    context = FakeContext()
    update, message = _callback("act:balance")
    asyncio.run(bot_adapter.act_balance(update, context))
    body = message.edits[0]
    assert "45 نقطة = 1$" in body
    assert "5.00$" in body
