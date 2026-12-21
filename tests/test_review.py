"""اختبارات قرار المراجعة: المالك وحده يقرر، ويحدّد النقاط."""

import asyncio

import pytest

import bot_adapter
import store

from test_wizard import FakeContext, FakeMessage, FakeUpdate, _callback


def test_uploaded_image_waits_for_the_owner_decision():
    """لا قبول آلي: كل صورة تبقى بانتظار قرار المالك."""
    store.register_user(4242, "tester")
    store.complete_onboarding(4242)
    context = FakeContext()
    context.user_data["category"] = "car"
    context.user_data["pending_photo"] = {
        "path": "x.jpg",
        "file_id": "f1",
        "category": "car",
        "points": 3,
        "score": 95,
        "note": "",
        "hash": "abc",
        "passed": True,
    }
    update = FakeUpdate(message=FakeMessage("سيارة حمراء أمام محل"))
    asyncio.run(bot_adapter.save_description(update, context))
    tasks = store.list_tasks(limit=10)
    assert len(tasks) == 1
    assert tasks[0]["status"] == "pending", "لا يُقبل تلقائياً"
    assert store.get_user(4242)["balance_cents"] == 0, "لا نقاط قبل موافقة المالك"


def _send_images(user_id: int, count: int, category: str = "car") -> list[str]:
    """ينشئ صوراً اليوم (لرفع عدّاد اليوم)."""
    ids = []
    for _ in range(count):
        ids.append(
            store.create_task(
                user_id=user_id, kind="upload", description="صورة", category=category, points=3
            )
        )
    return ids


def test_owner_can_set_the_points_when_accepting():
    """المالك يحدّد عدد النقاط عند القبول."""
    store.register_user(4242, "tester")
    store.complete_onboarding(4242)
    _send_images(4242, 3)
    task_id = store.create_task(
        user_id=4242, kind="upload", description="صورة", category="car", points=3
    )
    reviewed = store.review_task(task_id, "accepted", "", points=10)
    assert reviewed["status"] == "accepted"
    assert reviewed["points"] == 10
    assert reviewed["reward_cents"] == store.points_to_cents(10)
    assert store.get_user(4242)["balance_cents"] == store.points_to_cents(10)


def test_daily_bonus_penalty_applies_after_24_hours():
    """الخصم لا يُطبَّق عند القبول، بل بعد 24 ساعة إن لم يبلغ المستخدم 3 صور."""
    store.register_user(4242, "tester")
    store.complete_onboarding(4242)
    task_id = store.create_task(
        user_id=4242, kind="upload", description="صورة", category="car", points=10
    )
    reviewed = store.review_task(task_id, "accepted", "", points=10)
    assert reviewed["points"] == 10, "القبول يمنح كامل النقاط"
    assert store.get_user(4242)["balance_cents"] == store.points_to_cents(10)

    # نقدّم تاريخ الصورة أكثر من 24 ساعة حتى تستحق المعالجة.
    with store.connect() as connection:
        connection.execute(
            "UPDATE tasks SET created_at = ? WHERE id = ?",
            ("2020-01-01T00:00:00+00:00", task_id),
        )
    due = store.due_daily_penalties()
    assert any(row["user_id"] == 4242 for row in due)

    deducted = store.apply_daily_penalty(4242, "2020-01-01", 1, 10)
    assert deducted == 3, "35% من 10 نقاط"
    balance = store.get_user(4242)["balance_cents"]
    assert balance == store.points_to_cents(10) - store.points_to_cents(3)
    # الخصم مسجَّل في سجل الرصيد
    assert store.balance_logs(4242)


def test_daily_bonus_penalty_clears_with_three_images():
    store.register_user(4242, "tester")
    store.complete_onboarding(4242)
    _send_images(4242, 3)
    task_id = store.create_task(
        user_id=4242, kind="upload", description="صورة", category="car", points=10
    )
    reviewed = store.review_task(task_id, "accepted", "", points=10)
    assert reviewed["points"] == 10
    assert store.get_user(4242)["balance_cents"] == store.points_to_cents(10)


def test_wrong_category_penalty_deducts_twenty_dollars():
    """الإرسال خارج القسم المخصص: خصم 20$ من رصيد المستخدم."""
    store.register_user(4242, "tester")
    store.complete_onboarding(4242)
    task_id = store.create_task(
        user_id=4242, kind="upload", description="صورة", category="car", points=3
    )
    store.add_balance(4242, 5000)
    reviewed = store.review_task(task_id, "rejected", "ليست ضمن القسم المخصص", None, 2000)
    assert reviewed["status"] == "rejected"
    assert store.get_user(4242)["balance_cents"] == 5000 - 2000


def test_acceptance_without_points_keeps_the_recommended_ones():
    store.register_user(4242, "tester")
    store.complete_onboarding(4242)
    _send_images(4242, 3)
    task_id = store.create_task(
        user_id=4242, kind="upload", description="صورة", category="car", points=3
    )
    reviewed = store.review_task(task_id, "accepted", "")
    assert reviewed["points"] == 3
    assert store.get_user(4242)["balance_cents"] == store.points_to_cents(3)


def test_rejection_records_the_reason_without_points():
    store.register_user(4242, "tester")
    store.complete_onboarding(4242)
    task_id = store.create_task(
        user_id=4242, kind="upload", description="صورة", category="car", points=3
    )
    reviewed = store.review_task(task_id, "rejected", "ليست ضمن القسم المخصص")
    assert reviewed["status"] == "rejected"
    assert reviewed["reviewer_note"] == "ليست ضمن القسم المخصص"
    assert store.get_user(4242)["balance_cents"] == 0


def test_task_cannot_be_reviewed_twice():
    store.register_user(4242, "tester")
    store.complete_onboarding(4242)
    _send_images(4242, 3)
    task_id = store.create_task(user_id=4242, kind="upload", description="صورة", points=3)
    assert store.review_task(task_id, "accepted", "") is not None
    assert store.review_task(task_id, "accepted", "") is None
    balance = store.get_user(4242)["balance_cents"]
    assert balance == store.points_to_cents(3), "لا تُمنح النقاط مرتين"


def test_dashboard_review_accepts_custom_points():
    from fastapi.testclient import TestClient

    import dashboard

    client = TestClient(dashboard.app)
    store.register_user(4242, "tester")
    store.complete_onboarding(4242)
    _send_images(4242, 3)
    task_id = store.create_task(
        user_id=4242, kind="upload", description="صورة", category="car", points=3
    )
    response = client.post(
        "/api/tasks/review",
        json={"task_id": task_id, "decision": "accepted", "note": "", "points": 12},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["points"] == 12
    assert payload["amount"] == f"{store.points_to_cents(12) / 100:.2f}"
    assert store.get_user(4242)["balance_cents"] == store.points_to_cents(12)


def test_dashboard_reject_with_wrong_category_penalty():
    from fastapi.testclient import TestClient

    import dashboard

    client = TestClient(dashboard.app)
    store.register_user(4242, "tester")
    store.complete_onboarding(4242)
    store.add_balance(4242, 5000)
    task_id = store.create_task(
        user_id=4242, kind="upload", description="صورة", category="car", points=3
    )
    response = client.post(
        "/api/tasks/review",
        json={
            "task_id": task_id,
            "decision": "rejected",
            "note": "ليست ضمن القسم المخصص",
            "penalty_cents": 2000,
        },
    )
    assert response.status_code == 200
    assert response.json()["penalty_cents"] == 2000
    assert store.get_user(4242)["balance_cents"] == 3000
