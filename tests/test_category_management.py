"""اختبارات إدارة أنواع الصور: التعديل، الإضافة، التعطيل، والتحقق المنطقي."""

import asyncio

from fastapi.testclient import TestClient

import bot_adapter
import dashboard
import store
from test_wizard import FakeContext, FakeUpdate, _callback

client = TestClient(dashboard.app)


def test_owner_edits_survive_seed_categories_and_custom_types_remain():
    key = "test_custom_persist"
    store.upsert_category(
        key, "نوع تجريبي", "Test type", "🧪", "قسم تجريبي", 2, 5,
        daily_limit=3, active=True, theme_key="test_theme", theme_title="قسم تجريبي",
        gender="female", sort_order=7,
    )
    store.upsert_category(
        key, "نوع معدّل", "Edited type", "✨", "قسم معدّل", 4, 9,
        daily_limit=1, active=False, theme_key="test_theme", theme_title="قسم معدّل",
        gender="male", sort_order=2,
    )
    # إعادة البذر لا يجب أن تلغي تعديلات المالك ولا تحذف الأنواع المضافة.
    store.seed_categories()
    item = store.get_category(key)
    assert item is not None
    assert item["label_ar"] == "نوع معدّل"
    assert item["points_min"] == 4 and item["points_max"] == 9
    assert item["theme_key"] == "test_theme"
    assert item["theme_title"] == "قسم معدّل"
    assert item["gender"] == "male"
    assert item["sort_order"] == 2
    assert item["active"] == 0
    # حذف التنظيف
    store.delete_category(key)


def test_category_api_edit_validation_and_delete_guard():
    created = client.post(
        "/api/categories",
        json={
            "key": "test_api_type",
            "label_ar": "نوع API",
            "label_en": "API Type",
            "icon": "🛠️",
            "theme_key": "test_api_theme",
            "theme_title": "قسم API",
            "points_min": 1,
            "points_max": 3,
            "daily_limit": 2,
            "gender": "any",
            "sort_order": 10,
            "active": True,
            "create_only": True,
        },
    )
    assert created.status_code == 200
    item = created.json()["item"]
    assert item["key"] == "test_api_type" and item["theme_title"] == "قسم API"

    duplicate = client.post(
        "/api/categories",
        json={"key": "test_api_type", "label_ar": "مكرر", "create_only": True},
    )
    assert duplicate.status_code == 409

    bad_points = client.post(
        "/api/categories",
        json={
            "key": "test_bad_points",
            "label_ar": "نقاط خاطئة",
            "points_min": 5,
            "points_max": 2,
        },
    )
    assert bad_points.status_code == 400

    bad_key = client.post(
        "/api/categories", json={"key": "Bad Key!", "label_ar": "مفتاح خاطئ"}
    )
    assert bad_key.status_code == 400

    # تعديل الاسم والنقاط والقسم والفئة والحالة
    edited = client.post(
        "/api/categories",
        json={
            "key": "test_api_type",
            "label_ar": "نوع API المعدّل",
            "label_en": "Edited API Type",
            "icon": "🔧",
            "theme_key": "test_api_theme_2",
            "theme_title": "قسم API الثاني",
            "points_min": 5,
            "points_max": 8,
            "daily_limit": 0,
            "gender": "female",
            "sort_order": 3,
            "active": False,
        },
    )
    assert edited.status_code == 200
    updated = edited.json()["item"]
    assert updated["label_ar"] == "نوع API المعدّل"
    assert updated["points_min"] == 5 and updated["points_max"] == 8
    assert updated["theme_key"] == "test_api_theme_2"
    assert updated["theme_title"] == "قسم API الثاني"
    assert updated["gender"] == "female" and updated["sort_order"] == 3
    assert updated["active"] == 0

    listed = client.get("/api/categories").json()["items"]
    row = next(x for x in listed if x["key"] == "test_api_type")
    assert row["task_count"] == 0

    # نوع مرتبط بمهمة لا يمكن حذفه، ولكن يمكن تعطيله
    store.create_task(user_id=999, kind="upload", category="test_api_type", points=1)
    blocked = client.delete("/api/categories/test_api_type")
    assert blocked.status_code == 409
    assert "عطّله" in blocked.json()["detail"]
    assert client.patch("/api/categories/test_api_type?active=0").status_code == 200
    # تنظيف: حذف المهمة ثم النوع حتى لا تتأثر الاختبارات التالية
    with store.connect() as connection:
        connection.execute("DELETE FROM tasks WHERE category = 'test_api_type'")
    assert client.delete("/api/categories/test_api_type").status_code == 200


def test_disabled_category_shows_unavailable_message_to_user():
    key = "test_unavailable_cat"
    store.upsert_category(
        key, "نوع معطل", "Disabled type", "🚫", "قسم معطل", 1, 2,
        active=False, theme_key="test_unavailable_theme", theme_title="قسم معطل",
    )
    store.register_user(4242, "tester")
    store.set_gender(4242, "male")
    context = FakeContext()
    update, message = _callback(f"cat:{key}")
    result = asyncio.run(bot_adapter.pick_category(update, context))
    assert result == bot_adapter.MENU
    assert "category" not in context.user_data
    assert any("غير متوفر" in text for text in message.edits), "يجب إظهار رسالة عدم التوفر"

    # مجموعة كل أنواعها معطّلة تعرض نفس الرسالة
    context2 = FakeContext()
    update2, message2 = _callback("theme:test_unavailable_theme")
    result2 = asyncio.run(bot_adapter.pick_theme(update2, context2))
    assert result2 == bot_adapter.MENU
    assert any("غير متوفر" in text for text in message2.edits)
    store.delete_category(key)


def test_dashboard_page_has_professional_category_editor():
    store.upsert_category(
        "test_ui_cat", "نوع واجهة", "UI type", "🎨", "قسم واجهة", 2, 3,
        theme_key="test_ui_theme", theme_title="قسم واجهة",
    )
    page = client.get("/").text
    for expected in (
        "إدارة أنواع الصور والأقسام",
        "function editCategory(key)",
        "function cloneCategory(key)",
        "async function saveCategory()",
        "حفظ التعديلات",
        "نسخ كنوع جديد",
        "ترتيب العرض",
        "الفئة المستهدفة",
        "عذراً، هذا النوع غير متوفر حالياً",
        "لا يمكن حذف نوع مرتبط",
    ):
        assert expected in page, expected
    store.delete_category("test_ui_cat")
