"""اختبارات قواعد العمل في المخزن: الإحالات، المراجعة، السحب."""

from config import (
    PHOTO_REWARD_CENTS,
    REFERRAL_REWARD_CENTS,
    REFERRALS_PER_REWARD,
)
import store


def _registered(telegram_id: int, referred_by: int | None = None) -> dict:
    store.register_user(telegram_id, f"user{telegram_id}", referred_by)
    store.complete_onboarding(telegram_id)
    return store.get_user(telegram_id)


def test_registration_creates_user_with_zero_balance():
    store.register_user(1001, "ali")
    user = store.get_user(1001)
    assert user is not None
    assert user["balance_cents"] == 0
    assert user["consent_at"] is None
    assert user["language"] == "ar"


def test_referral_count_and_reward_after_threshold():
    _registered(2000)
    for index in range(REFERRALS_PER_REWARD):
        _registered(3000 + index, referred_by=2000)
    inviter = store.get_user(2000)
    assert inviter["referral_count"] == REFERRALS_PER_REWARD
    assert inviter["referral_rewards"] == 1
    assert inviter["balance_cents"] == REFERRAL_REWARD_CENTS


def test_referral_reward_not_granted_before_threshold():
    _registered(2100)
    for index in range(REFERRALS_PER_REWARD - 1):
        _registered(3100 + index, referred_by=2100)
    inviter = store.get_user(2100)
    assert inviter["referral_count"] == REFERRALS_PER_REWARD - 1
    assert inviter["balance_cents"] == 0


def test_review_accepted_adds_reward_once():
    user = _registered(4000)
    task_id = store.create_task(user_id=4000, kind="upload", file_path="x.jpg")
    assert store.get_task(task_id)["reward_cents"] == PHOTO_REWARD_CENTS

    reviewed = store.review_task(task_id, "accepted", "جيدة")
    assert reviewed["status"] == "accepted"
    assert store.get_user(4000)["balance_cents"] == PHOTO_REWARD_CENTS

    # المراجعة الثانية لا تمنح المكافأة مرة أخرى.
    assert store.review_task(task_id, "accepted", "مرة أخرى") is None
    assert store.get_user(4000)["balance_cents"] == PHOTO_REWARD_CENTS


def test_review_rejected_then_reopen_clears_note():
    _registered(4100)
    task_id = store.create_task(user_id=4100, kind="upload", file_path="y.jpg")
    store.review_task(task_id, "rejected", "جودة منخفضة")
    assert store.get_task(task_id)["reviewer_note"] == "جودة منخفضة"

    store.reopen_task(task_id)
    task = store.get_task(task_id)
    assert task["status"] == "pending"
    assert task["reviewer_note"] is None
    assert task["reviewed_at"] is None
    assert store.get_user(4100)["balance_cents"] == 0


def test_task_summary_counts_each_status():
    _registered(4200)
    accepted = store.create_task(user_id=4200, kind="upload", file_path="a.jpg")
    rejected = store.create_task(user_id=4200, kind="upload", file_path="b.jpg")
    store.create_task(user_id=4200, kind="caption", description="وصف")
    store.review_task(accepted, "accepted")
    store.review_task(rejected, "rejected")

    summary = store.user_task_summary(4200)
    assert summary == {"accepted": 1, "rejected": 1, "pending": 1}


def test_withdrawal_lifecycle_deducts_then_refunds_on_rejection():
    user = _registered(5000)
    store.add_balance(5000, 1000)
    withdrawal_id = store.create_withdrawal(5000, 500, "paypal", "a@b.c")
    assert store.get_user(5000)["balance_cents"] == 500

    row = store.set_withdrawal_status(withdrawal_id, "rejected")
    assert row["status"] == "rejected"
    assert store.get_user(5000)["balance_cents"] == 1000


def test_withdrawal_paid_does_not_refund():
    _registered(5100)
    store.add_balance(5100, 1000)
    withdrawal_id = store.create_withdrawal(5100, 700, "shamcash", "123")
    store.set_withdrawal_status(withdrawal_id, "paid")
    assert store.get_user(5100)["balance_cents"] == 300

    # تغيير الحالة بعد الدفع لا يعيد الرصيد.
    store.set_withdrawal_status(withdrawal_id, "rejected")
    assert store.get_user(5100)["balance_cents"] == 300


def test_withdrawal_rejected_when_balance_insufficient():
    _registered(5200)
    store.add_balance(5200, 100)
    try:
        store.create_withdrawal(5200, 500, "paypal", "a@b.c")
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("كان يجب رفض السحب")
    assert store.get_user(5200)["balance_cents"] == 100


def test_withdrawal_totals_by_user():
    _registered(6000)
    _registered(6001)
    store.add_balance(6000, 2000)
    store.add_balance(6001, 2000)
    store.create_withdrawal(6000, 300, "paypal", "a@b.c")
    store.create_withdrawal(6000, 700, "paypal", "a@b.c")
    store.create_withdrawal(6001, 100, "paypal", "d@e.f")

    totals = store.withdrawal_totals_by_user()
    assert totals[6000] == {"requests": 2, "total_cents": 1000}
    assert totals[6001] == {"requests": 1, "total_cents": 100}


def test_commands_queue_is_scoped_by_source():
    message_id = store.add_message(
        source="bot", chat_id="1", text="رسالة", message_ref="5"
    )
    command_id = store.add_command(message_id, "bot", "mark")
    assert [c["id"] for c in store.pending_commands("bot")] == [command_id]
    assert store.pending_commands("user") == []

    store.finish_command(command_id, True, "تم")
    assert store.pending_commands("bot") == []
