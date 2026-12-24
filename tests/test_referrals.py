"""اختبارات روابط الإحالة من اللوحة: التوليد، تحديد المكافأة، الإرسال، والاحتساب."""

import asyncio
from types import SimpleNamespace

from fastapi.testclient import TestClient

import bot_adapter
import dashboard
import store
from test_wizard import FakeContext, FakeMessage, FakeUpdate

client = TestClient(dashboard.app)


def _user(uid: int, username: str = "tester") -> int:
    store.register_user(uid, username)
    store.complete_onboarding(uid)
    return uid


def test_referral_link_generation_update_rotate_and_send(monkeypatch):
    monkeypatch.setattr(dashboard, "_get_bot_username", lambda: "profit_test_bot")
    uid = _user(8501, "referrer")

    info = client.get("/api/referral-info").json()
    assert info["bot_username"] == "profit_test_bot"
    assert info["link_prefix"] == "https://t.me/profit_test_bot?start=ref_"

    generated = client.post(
        f"/api/users/{uid}/referral-link", json={"reward_cents": 250}
    )
    assert generated.status_code == 200
    data = generated.json()
    assert data["reward_cents"] == 250 and data["reward_usd"] == "2.50"
    assert data["link"].startswith("https://t.me/profit_test_bot?start=ref_")
    code = data["code"]

    # تحديث المكافأة يحافظ على الرابط نفسه
    updated = client.post(
        f"/api/users/{uid}/referral-link", json={"reward_cents": 400}
    ).json()
    assert updated["code"] == code and updated["reward_cents"] == 400

    # توليد رابط جديد يعطّل القديم
    rotated = client.post(
        f"/api/users/{uid}/referral-link", json={"reward_cents": 150, "rotate": True}
    ).json()
    assert rotated["code"] != code
    assert store.get_referral_link_by_code(code, active_only=True) is None
    assert store.get_active_referral_link(uid)["code"] == rotated["code"]

    # الإرسال في محادثة البوت يستخدم القالب ويضع الإشعار في الطابور
    sent = client.post(f"/api/users/{uid}/referral-link/send", json={})
    assert sent.status_code == 200
    payload = sent.json()
    assert payload["link"] == rotated["link"]
    assert "1.50" in payload["text"] and rotated["link"] in payload["text"]
    notification = store.get_notification(payload["notification_id"])
    assert notification["kind"] == "referral" and notification["status"] == "queued"
    commands = store.pending_commands("bot")
    assert commands and commands[-1]["action"] == "notify"
    actions = [a["action"] for a in store.list_admin_actions(limit=20)]
    assert "إرسال رابط إحالة" in actions

    # قائمة المستخدمين تعرض الرابط النشط ومكافأته
    row = next(u for u in client.get("/api/users").json()["items"] if u["telegram_id"] == uid)
    assert row["referral_link"]["code"] == rotated["code"]
    assert row["referral_link"]["reward_cents"] == 150

    # الكشف العام عبر /api/users/{id}/referral-link
    again = client.get(f"/api/users/{uid}/referral-link").json()
    assert again["link"] == rotated["link"] and again["reward_usd"] == "1.50"


def test_start_with_generated_referral_link_awards_exact_reward_per_referral(monkeypatch):
    inviter = _user(8600, "inviter")
    link = store.create_or_update_referral_link(inviter, 325)
    assert link and link["code"]

    # مستخدم جديد يبدأ عبر رابط الإحالة (بعد التقاط /start الصامت الذي ينشئ صف المستخدم)
    new_user_id = 8601
    store.touch_user_activity(new_user_id, "friend", "Friend Name")
    context = FakeContext(args=[f"ref_{link['code']}"])
    update = FakeUpdate(message=FakeMessage("/start", message_id=1))
    update.effective_user = SimpleNamespace(
        id=new_user_id, username="friend", full_name="Friend Name",
        first_name="Friend", last_name="Name",
    )
    update.effective_chat = SimpleNamespace(id=new_user_id)
    asyncio.run(bot_adapter.start(update, context))

    friend = store.get_user(new_user_id)
    assert friend["referred_by"] == inviter
    assert friend["referral_link_code"] == link["code"]
    assert friend["referral_reward_cents"] == 325

    balance_before = store.get_user(inviter)["balance_cents"]
    store.complete_onboarding(new_user_id)
    inviter_after = store.get_user(inviter)
    assert inviter_after["referral_count"] == 1
    assert inviter_after["balance_cents"] == balance_before + 325
    assert inviter_after["referral_rewards"] == 1
    logs = store.balance_logs(inviter, limit=10)
    assert any(log["amount_cents"] == 325 and "إحالة" in (log["reason"] or "") for log in logs)
    # طلب الإشعار للمُحيل مُدرج
    notes = store.list_notifications(limit=10, user_id=inviter)
    assert any(n["kind"] == "referral" and "3.25" in n["text"] for n in notes)
    assert store.get_referral_link_by_code(link["code"])["uses"] == 1


def test_zero_reward_referral_counts_without_balance_and_self_referral_ignored():
    inviter = _user(8700, "inviter0")
    link = store.create_or_update_referral_link(inviter, 0)
    store.register_user(8701, "friend0", inviter, link["code"], 0)
    store.complete_onboarding(8701)
    assert store.get_user(inviter)["referral_count"] == 1
    assert store.get_user(inviter)["balance_cents"] == 0
    assert not any(n["kind"] == "referral" for n in store.list_notifications(limit=10, user_id=inviter))

    # المستخدم لا يستطيع إحالة نفسه برابطه
    context = FakeContext(args=[f"ref_{link['code']}"])
    update = FakeUpdate(message=FakeMessage("/start"))
    update.effective_user = SimpleNamespace(id=inviter, username="inviter0", full_name="Inviter")
    asyncio.run(bot_adapter.start(update, context))
    assert store.get_user(inviter)["referred_by"] is None


def test_dashboard_shows_generated_link_for_conversation_profile(monkeypatch):
    monkeypatch.setattr(dashboard, "_get_bot_username", lambda: "profit_test_bot")
    uid = _user(8800, "chat_referrer")
    link = client.post(f"/api/users/{uid}/referral-link", json={"reward_cents": 100}).json()
    store.add_incoming_message(
        telegram_id=uid, chat_id=str(uid), kind="text", text="مرحبا", message_ref="9"
    )
    detail = client.get(f"/api/conversations/{uid}").json()
    assert detail["profile"]["referral_link"]["code"] == link["code"]
    page = client.get("/").text
    for expected in (
        "async function generateReferral(id, prefix, rotate)",
        "async function sendReferral(id)",
        "function copyReferral(code)",
        "مكافأة كل إحالة ($)",
        "توليد الرابط",
        "إرسال في المحادثة",
    ):
        assert expected in page, expected
