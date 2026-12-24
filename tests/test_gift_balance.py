"""اختبارات قسم هدية الرصيد وإضافة الرصيد الدقيقة فوق الرصيد الحالي."""

from fastapi.testclient import TestClient

import dashboard
import store

client = TestClient(dashboard.app)


def _user(uid: int, balance_cents: int = 0) -> int:
    store.register_user(uid, "gift_user")
    store.complete_onboarding(uid)
    if balance_cents:
        store.adjust_balance(uid, balance_cents, "رصيد افتتاحي")
    return uid


def test_gift_adds_on_top_of_existing_balance_and_notifies():
    uid = _user(8901, 50)
    response = client.post(
        f"/api/users/{uid}/gift", json={"amount_cents": 100, "note": "عيد ميلاد سعيد"}
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["amount_cents"] == 100
    assert payload["previous_balance_cents"] == 50
    assert payload["balance_cents"] == 150
    assert payload["balance_usd"] == "1.50"
    assert payload["notified"] is True

    user = store.get_user(uid)
    assert user["balance_cents"] == 150
    logs = store.balance_logs(uid, limit=10)
    assert logs[0]["amount_cents"] == 100
    assert "هدية" in logs[0]["reason"] and "عيد ميلاد" in logs[0]["reason"]

    notification = store.get_notification(payload["notification_id"])
    assert notification["kind"] == "gift" and notification["status"] == "queued"
    assert "1.00" in notification["text"] and "1.50" in notification["text"]
    assert "عيد ميلاد سعيد" in notification["text"]
    commands = store.pending_commands("bot")
    assert commands and commands[-1]["action"] == "notify"

    actions = [a["action"] for a in store.list_admin_actions(limit=20)]
    assert "إضافة هدية رصيد" in actions


def test_gift_validation():
    uid = _user(8902, 0)
    assert client.post(f"/api/users/{uid}/gift", json={"amount_cents": 0}).status_code == 400
    assert client.post(f"/api/users/{uid}/gift", json={"amount_cents": -50}).status_code == 400
    assert client.post(f"/api/users/{uid}/gift", json={"amount_cents": 10**9}).status_code == 400
    assert client.post("/api/users/9999999/gift", json={"amount_cents": 100}).status_code == 404
    assert store.get_user(uid)["balance_cents"] == 0


def test_balance_add_uses_exact_amount_in_cents():
    uid = _user(8903, 147)
    response = client.patch(
        f"/api/users/{uid}/balance",
        json={"mode": "add", "amount": 100, "reason": "إضافة 1$"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["difference_cents"] == 100
    assert body["balance_cents"] == 247
    assert store.get_user(uid)["balance_cents"] == 247


def test_dashboard_has_gift_section_and_empty_balance_amount_input():
    page = client.get("/").text
    for expected in (
        "إضافة رصيد إضافي كهدية (فوق الرصيد الحالي)",
        "async function sendGift(id, btn)",
        "🎁 إضافة كهدية",
        "إضافة '+amount.toFixed(2)+'$ فوق الرصيد الحالي",
        'id="balAmount-${id}" type="number" min="0" step="0.01" placeholder="مثال: 1.00"',
        "أدخل المبلغ بالدولار في الحقل الفارغ",
    ):
        assert expected in page, expected
    # الحقل لم يعد مملوءاً مسبقاً بالرصيد الحالي
    assert 'id="balAmount-${id}" type="number" step="0.01" value="${(u.balance_cents/100).toFixed(2)}"' not in page
