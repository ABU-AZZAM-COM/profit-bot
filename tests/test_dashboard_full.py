"""اختبار شامل للوحة التحكم: كل نقطة نهاية + عناصر الواجهة."""

import pytest
from fastapi.testclient import TestClient

import dashboard
import store

client = TestClient(dashboard.app)


@pytest.fixture(autouse=True)
def clean():
    yield


def _user(user_id: int = 4242, username: str = "tester"):
    store.register_user(user_id, username)
    store.complete_onboarding(user_id)
    store.set_wallet(user_id, "shamcash", "67a498f1c6af4bc88c483a91132f22db")


# ---------------------------------------------------------------- الصفحة


def test_page_renders_all_tabs():
    response = client.get("/")
    assert response.status_code == 200
    page = response.text
    for tab in ("المهام", "الوارد", "مخزون الصور", "المستخدمون", "السحوبات", "أكواد الدخول", "أنواع الصور"):
        assert tab in page
    assert 'id="stats"' in page
    assert 'id="taskStatus"' in page
    assert 'id="taskCategory"' in page
    assert 'id="taskQuery"' in page
    # حقول القرار: النقاط الممنوحة والنقاط المخصومة
    assert "points-${t.id}" in page
    assert "penalty-${t.id}" in page


# ---------------------------------------------------------------- المهام


def test_stats_endpoint():
    _user()
    store.create_task(user_id=4242, kind="upload", description="صورة", category="car", points=3)
    payload = client.get("/api/stats").json()
    assert payload["pending_tasks"] >= 1
    assert payload["points_per_dollar"] == 45
    assert payload["daily_min_images"] == 3
    assert payload["daily_penalty_percent"] == 35
    assert payload["wrong_category_penalty_cents"] == 2000


def test_tasks_filters():
    _user()
    store.create_task(user_id=4242, kind="upload", description="سيارة حمراء", category="car", points=3)
    store.create_task(user_id=4242, kind="caption", description="وصف سوق", stock_id="x", points=5)

    pending = client.get("/api/tasks?status=pending").json()["items"]
    assert len(pending) >= 2

    by_category = client.get("/api/tasks?status=pending&category=car").json()["items"]
    assert by_category and all(item["category"] == "car" for item in by_category)

    by_query = client.get("/api/tasks?status=pending&query=سوق").json()["items"]
    assert by_query and any("سوق" in item["description"] for item in by_query)

    empty = client.get("/api/tasks?status=pending&category=لا_يوجد").json()["items"]
    assert empty == []


def test_review_accept_with_custom_points():
    _user()
    # ثلاث صور اليوم حتى لا يُطبَّق خصم 35%
    for _ in range(3):
        store.create_task(user_id=4242, kind="upload", description="صورة", category="car", points=3)
    task_id = store.create_task(user_id=4242, kind="upload", description="صورة", category="car", points=3)
    response = client.post(
        "/api/tasks/review",
        json={"task_id": task_id, "decision": "accepted", "note": "", "points": 9},
    )
    assert response.status_code == 200
    assert response.json()["points"] == 9
    assert store.get_user(4242)["balance_cents"] == store.points_to_cents(9)


def test_review_reject_with_reason_only():
    _user()
    task_id = store.create_task(user_id=4242, kind="upload", description="صورة", category="car", points=3)
    response = client.post(
        "/api/tasks/review",
        json={"task_id": task_id, "decision": "rejected", "note": "جودة منخفضة"},
    )
    assert response.status_code == 200
    assert response.json()["penalty_cents"] == 0
    assert store.get_task(task_id)["reviewer_note"] == "جودة منخفضة"


def test_review_reject_with_points_penalty():
    _user()
    store.add_balance(4242, 5000)
    task_id = store.create_task(user_id=4242, kind="upload", description="صورة", category="car", points=3)
    response = client.post(
        "/api/tasks/review",
        json={
            "task_id": task_id,
            "decision": "rejected",
            "note": "ليست ضمن القسم المخصص",
            "penalty_points": 20,
        },
    )
    assert response.status_code == 200
    assert response.json()["penalty_cents"] == store.points_to_cents(20)
    assert store.get_user(4242)["balance_cents"] == 5000 - store.points_to_cents(20)


def test_review_errors():
    _user()
    missing = client.post(
        "/api/tasks/review", json={"task_id": "nope", "decision": "accepted"}
    )
    assert missing.status_code == 404

    bad = client.post("/api/tasks/review", json={"task_id": "x", "decision": "maybe"})
    assert bad.status_code == 400

    task_id = store.create_task(user_id=4242, kind="upload", description="صورة", points=3)
    client.post("/api/tasks/review", json={"task_id": task_id, "decision": "accepted"})
    again = client.post("/api/tasks/review", json={"task_id": task_id, "decision": "accepted"})
    assert again.status_code == 409


# ---------------------------------------------------------------- المخزون


def test_stock_lifecycle():
    response = client.post(
        "/api/stock",
        files={"file": ("pic.png", b"\x89PNG\r\n\x1a\n" + b"0" * 40, "image/png")},
        data={"label": "اختبار"},
    )
    assert response.status_code == 200
    stock_id = response.json()["id"]

    items = client.get("/api/stock").json()["items"]
    assert any(item["id"] == stock_id for item in items)

    assert client.patch(f"/api/stock/{stock_id}?active=0").status_code == 200
    assert client.delete(f"/api/stock/{stock_id}").status_code == 200
    assert client.patch(f"/api/stock/{stock_id}?active=0").status_code == 404


def test_stock_rejects_non_image():
    response = client.post(
        "/api/stock",
        files={"file": ("note.txt", b"hello", "text/plain")},
        data={"label": ""},
    )
    assert response.status_code == 400


# ---------------------------------------------------------------- المستخدمون والسحوبات


def test_users_list_and_ban():
    _user()
    items = client.get("/api/users").json()["items"]
    assert any(item["telegram_id"] == 4242 for item in items)
    assert client.patch("/api/users/4242?banned=1").status_code == 200
    assert store.get_user(4242)["banned"] == 1
    assert client.patch("/api/users/4242?banned=0").status_code == 200
    assert client.patch("/api/users/999999?banned=1").status_code == 404


def test_withdrawals_flow():
    _user()
    store.add_balance(4242, 5000)
    withdrawal_id = store.create_withdrawal(4242, 500, "shamcash", "addr")
    items = client.get("/api/withdrawals").json()["items"]
    assert any(item["id"] == withdrawal_id for item in items)

    assert client.patch(f"/api/withdrawals/{withdrawal_id}?status=paid").status_code == 200
    assert client.patch(f"/api/withdrawals/{withdrawal_id}?status=wrong").status_code == 400
    assert client.patch("/api/withdrawals/999999?status=paid").status_code == 404


# ---------------------------------------------------------------- الأكواد والأنواع


def test_codes_lifecycle():
    added = client.post("/api/codes", json={"code": "#SF5124", "label": "المالك", "max_uses": 0})
    assert added.status_code == 200
    assert added.json()["item"]["code"] == "#SF5124"
    assert any(item["code"] == "#SF5124" for item in client.get("/api/codes").json()["items"])
    assert client.patch("/api/codes/%23SF5124?active=0").status_code == 200
    assert client.delete("/api/codes/%23SF5124").status_code == 200
    assert client.post("/api/codes", json={"code": "  "}).status_code == 400


def test_categories_lifecycle():
    saved = client.post(
        "/api/categories",
        json={
            "key": "street_test",
            "label_ar": "شارع",
            "label_en": "Street",
            "icon": "🏙️",
            "group_name": "مدينة",
            "theme_key": "city",
            "theme_title": "مدينة",
            "points_min": 2,
            "points_max": 4,
            "daily_limit": 5,
        },
    )
    assert saved.status_code == 200
    key = saved.json()["item"]["key"]
    item = next(i for i in client.get("/api/categories").json()["items"] if i["key"] == key)
    assert item["points_max"] == 4
    assert item["daily_limit"] == 5
    assert client.patch(f"/api/categories/{key}?active=0").status_code == 200
    assert client.delete(f"/api/categories/{key}").status_code == 200
    assert client.delete(f"/api/categories/{key}").status_code == 404


def test_categories_require_key_and_label():
    assert client.post("/api/categories", json={"label_ar": "بلا مفتاح"}).status_code == 400
    assert client.post("/api/categories", json={"key": "بلا_اسم"}).status_code == 400


# ---------------------------------------------------------------- الوسائط


def test_media_is_served():
    path = store.MEDIA_DIR / "dashboard_probe.txt"
    path.write_text("probe", encoding="utf-8")
    try:
        response = client.get("/media/dashboard_probe.txt")
        assert response.status_code == 200
        assert "probe" in response.text
    finally:
        path.unlink(missing_ok=True)


def test_messages_endpoint():
    store.add_message(source="bot", chat_id="1", text="رسالة", message_ref="1")
    payload = client.get("/api/messages").json()
    assert "items" in payload and "stats" in payload


def test_action_requires_known_action():
    response = client.post("/api/action", json={"message_id": "x", "action": "nope"})
    assert response.status_code == 400


# ---------------------------------------------------------------- التحسينات


def test_categories_tab_uses_global_points_variable():
    page = client.get("/").text
    assert "كل ${POINTS_PER_DOLLAR} نقطة = 1$" in page
    assert "${stats.points_per_dollar" not in page
    assert 'data-tab="audit"' in page


def test_bulk_review_accepts_multiple_tasks():
    _user()
    ids = [
        store.create_task(user_id=4242, kind="upload", description=f"صورة {i}", category="car", points=3)
        for i in range(2)
    ]
    response = client.post(
        "/api/tasks/bulk-review", json={"task_ids": ids, "decision": "accepted"}
    )
    assert response.status_code == 200
    assert response.json() == {"ok": True, "done": 2, "failed": 0}
    assert all(store.get_task(task_id)["status"] == "accepted" for task_id in ids)


def test_audit_log_records_balance_and_bulk_actions():
    _user()
    client.patch(
        "/api/users/4242/balance",
        json={"mode": "add", "amount": 100, "reason": "مكافأة"},
    )
    task_id = store.create_task(user_id=4242, kind="upload", description="صورة", category="car", points=3)
    client.post(
        "/api/tasks/bulk-review", json={"task_ids": [task_id], "decision": "accepted"}
    )
    items = client.get("/api/audit").json()["items"]
    actions = {item["action"] for item in items}
    assert "تعديل رصيد" in actions
    assert "مراجعة مهمة" in actions
