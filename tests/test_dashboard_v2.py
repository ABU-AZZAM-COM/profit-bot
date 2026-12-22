"""اختبارات ميزات لوحة التحكم الجديدة (الملف الكامل/الكشف/التصدير/البث)."""

from fastapi.testclient import TestClient

import dashboard
import store

client = TestClient(dashboard.app)


def _seed_user(user_id: int = 7101) -> int:
    store.register_user(user_id, "v2user")
    store.complete_onboarding(user_id)
    store.set_wallet(user_id, "shamcash", "00112233445566778899aabbccddeeff")
    # مهمة مقبولة لإنشاء حركة رصيد
    task_id = store.create_task(user_id=user_id, kind="upload", description="صورة اختبار", category="car", points=10)
    store.review_task(task_id, "accepted", note="ok", points=10)
    # تعديل يدوي
    store.adjust_balance(user_id, 150, "مكافأة يدوية")
    # سحب
    store.create_withdrawal(user_id, 100, "shamcash", "00112233445566778899aabbccddeeff")
    return user_id


def test_user_ledger_endpoint_returns_statement():
    uid = _seed_user(7101)
    res = client.get(f"/api/users/{uid}/ledger")
    assert res.status_code == 200
    payload = res.json()
    assert payload["user"]["telegram_id"] == uid
    assert "opening_balance_cents" in payload
    assert "closing_balance_cents" in payload
    assert payload["count"] == len(payload["events"])
    kinds = {e["kind"] for e in payload["events"]}
    assert "task_reward" in kinds
    assert "balance_log" in kinds
    assert any("withdrawal" in k for k in kinds)
    # كل حدث له رصيد تراكمي
    assert all("running_balance_cents" in e for e in payload["events"])


def test_user_ledger_csv_export():
    uid = _seed_user(7102)
    res = client.get(f"/api/users/{uid}/ledger.csv")
    assert res.status_code == 200
    assert "text/csv" in res.headers["content-type"]
    assert "attachment;" in res.headers.get("content-disposition", "")
    body = res.text
    assert "date,kind,label" in body
    assert "task_reward" in body


def test_users_csv_export():
    _seed_user(7103)
    res = client.get("/api/export/users.csv")
    assert res.status_code == 200
    assert "telegram_id" in res.text
    assert "7103" in res.text


def test_commands_endpoint_lists_commands():
    uid = _seed_user(7104)
    store.add_command(None, "bot", "notify", {"user_id": uid, "text": "مرحبا"})
    res = client.get("/api/commands")
    assert res.status_code == 200
    items = res.json()["items"]
    assert any(item["action"] == "notify" for item in items)


def test_broadcast_queues_notifications_and_logs_action():
    import json

    u1 = _seed_user(7105)
    u2 = _seed_user(7106)
    res = client.post("/api/broadcast", json={"text": "رسالة جماعية", "user_ids": [u1, u2]})
    assert res.status_code == 200
    assert res.json() == {"ok": True, "sent": 2}
    queued = []
    for c in store.list_commands(limit=50):
        if c.get("action") != "notify":
            continue
        payload = c.get("payload")
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except Exception:
                payload = {}
        if isinstance(payload, dict) and payload.get("text") == "رسالة جماعية":
            queued.append(c)
    assert len(queued) == 2
    actions = [a["action"] for a in store.list_admin_actions(limit=20)]
    assert "إشعار جماعي" in actions


def test_system_endpoint_returns_safe_shape():
    res = client.get("/api/system")
    assert res.status_code == 200
    payload = res.json()
    assert payload["ok"] is True
    assert "processes" in payload
    assert "warnings" in payload
    assert "db_path" in payload
    # لا أسرار
    assert "BOT_TOKEN" not in str(payload)
    assert "API_HASH" not in str(payload)
