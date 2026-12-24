"""اختبارات إشعارات الرصيد والسحوبات وربط اللوحة بقائمة أوامر البوت."""

import asyncio
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

import bot_adapter
import dashboard
import store

client = TestClient(dashboard.app)


def _user(uid: int = 8101, language: str = "ar") -> int:
    store.register_user(uid, "tester")
    store.complete_onboarding(uid)
    store.set_language(uid, language)
    return uid


def _notifications() -> list[dict]:
    result = []
    for command in store.pending_commands("bot"):
        payload = command.get("payload")
        if isinstance(payload, str):
            payload = json.loads(payload)
        if command.get("action") == "notify":
            result.append(payload)
    return result


def test_balance_add_notifies_user_and_bot_delivers_it():
    uid = _user()
    response = client.patch(
        f"/api/users/{uid}/balance",
        json={"mode": "add", "amount": 500, "reason": "مكافأة"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["balance_cents"] == 500
    assert body["difference_cents"] == 500
    assert body["notified"] is True

    queued = _notifications()
    assert len(queued) == 1
    assert queued[0]["user_id"] == uid
    assert "5.00" in queued[0]["text"]
    assert "مكافأة" in queued[0]["text"]

    sent = []

    class Bot:
        async def send_message(self, chat_id, text):
            sent.append((chat_id, text))

    command = store.pending_commands("bot")[0]
    asyncio.run(bot_adapter._run_command(SimpleNamespace(bot=Bot(), user_data={}), command))
    assert sent and sent[0][0] == uid
    assert "5.00" in sent[0][1]
    assert store.pending_commands("bot") == []


def test_balance_subtract_and_no_change_behaviour():
    uid = _user(8102)
    client.patch(f"/api/users/{uid}/balance", json={"mode": "add", "amount": 1000, "reason": "إيداع"})
    response = client.patch(
        f"/api/users/{uid}/balance",
        json={"mode": "subtract", "amount": 300, "reason": "تصحيح"},
    )
    assert response.status_code == 200
    assert response.json()["balance_cents"] == 700
    assert response.json()["difference_cents"] == -300
    assert response.json()["notified"] is True
    assert any("-3.00" in item["text"] for item in _notifications())

    # تعيين نفس الرصيد الحالي لا يرسل إشعاراً جديداً
    before = len(_notifications())
    same = client.patch(
        f"/api/users/{uid}/balance",
        json={"mode": "set", "amount": 700, "reason": "بلا تغيير"},
    )
    assert same.status_code == 200
    assert same.json()["notified"] is False
    assert len(_notifications()) == before


def test_withdrawal_paid_and_rejected_notify_user():
    uid = _user(8103)
    client.patch(f"/api/users/{uid}/balance", json={"mode": "add", "amount": 5000, "reason": "رصيد"})
    paid_id = store.create_withdrawal(uid, 500, "shamcash", "addr-1")
    res = client.patch(f"/api/withdrawals/{paid_id}?status=paid")
    assert res.status_code == 200 and res.json()["notified"] is True
    assert any("paid" in item["text"].lower() or "دفع" in item["text"] for item in _notifications())

    rejected_id = store.create_withdrawal(uid, 400, "shamcash", "addr-2")
    before = len(_notifications())
    res2 = client.patch(f"/api/withdrawals/{rejected_id}?status=rejected")
    assert res2.status_code == 200 and res2.json()["notified"] is True
    assert len(_notifications()) == before + 1
    assert any("رفض" in item["text"] and "رصيدك" in item["text"] for item in _notifications())


def test_panel_contains_balance_function_and_buttons():
    page = client.get("/").text
    assert "async function setBalance(id, mode, btn)" in page
    assert "setBalance(${id},'add',this)" in page
    assert "setBalance(${id},'subtract',this)" in page
    assert "async function notifyUser(id)" in page
    assert "async function sendBroadcast()" in page
