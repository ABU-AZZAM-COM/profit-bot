"""اختبارات واجهات اللوحة المحلية."""

from fastapi.testclient import TestClient

import dashboard
import store

client = TestClient(dashboard.app)


def test_messages_endpoint_returns_stats():
    response = client.get("/api/messages")
    assert response.status_code == 200
    payload = response.json()
    assert "items" in payload
    assert "users" in payload["stats"]


def test_tasks_endpoint_accepts_empty_status_as_all():
    store.register_user(9001, "tester")
    store.create_task(user_id=9001, kind="upload", file_path="a.jpg")
    filtered = client.get("/api/tasks?status=pending").json()["items"]
    everything = client.get("/api/tasks?status=").json()["items"]
    assert len(filtered) == len(everything) == 1


def test_review_unknown_task_returns_404():
    response = client.post("/api/tasks/review", json={"task_id": "missing", "decision": "accepted"})
    assert response.status_code == 404


def test_review_twice_returns_conflict():
    store.register_user(9002, "tester")
    store.complete_onboarding(9002)
    task_id = store.create_task(user_id=9002, kind="upload", file_path="b.jpg")
    first = client.post("/api/tasks/review", json={"task_id": task_id, "decision": "accepted"})
    assert first.status_code == 200
    second = client.post("/api/tasks/review", json={"task_id": task_id, "decision": "accepted"})
    assert second.status_code == 409


def test_review_rejected_sends_reason_to_user():
    store.register_user(9003, "tester")
    store.complete_onboarding(9003)
    task_id = store.create_task(user_id=9003, kind="upload", file_path="c.jpg")
    response = client.post(
        "/api/tasks/review",
        json={"task_id": task_id, "decision": "rejected", "note": "جودة منخفضة"},
    )
    assert response.status_code == 200
    queued = store.pending_commands("bot")
    assert queued, "يجب جدولة إشعار للمستخدم"
    assert "جودة منخفضة" in queued[0]["payload"]


def test_users_endpoint_includes_withdrawal_totals():
    store.register_user(9004, "tester")
    store.add_balance(9004, 1000)
    store.create_withdrawal(9004, 400, "paypal", "a@b.c")
    items = client.get("/api/users").json()["items"]
    row = next(item for item in items if item["telegram_id"] == 9004)
    assert row["withdrawal_requests"] == 1
    assert row["withdrawn_cents"] == 400


def test_stock_upload_rejects_non_image():
    response = client.post(
        "/api/stock",
        files={"file": ("note.txt", b"hello", "text/plain")},
        data={"label": "test"},
    )
    assert response.status_code == 400
