"""اختبار خريطة التنقّل: كل زر له وجهة معروفة، وكل شاشة لها طريق رجوع."""

import pytest

import ui

# وجهة كل زر — أي callback غير مذكور هنا يُعدّ خطأ ربط.
KNOWN_TARGETS = {
    "start",
    "lang:ar",
    "lang:en",
    "wallet:paypal",
    "wallet:shamcash",
    "wallet:google",
    "agree",
    "back:language",
    "back:wallet",
    "back:address",
    "back:terms",
    "back:account",
    "back:menu",
    "menu",
    "cancel",
    "act:upload",
    "act:caption",
    "act:balance",
    "act:account",
    "act:withdraw",
    "act:help",
    "act:change_wallet",
}

MENU_SCREENS = ("upload", "caption", "balance", "account", "withdraw", "help", "wallet_change")
WIZARD_SCREENS = ("language", "wallet", "address", "terms")

SCREENS = {
    "start": lambda: ui.start_screen("ar"),
    "language": lambda: ui.language_screen("ar"),
    "wallet": lambda: ui.wallet_screen("ar"),
    "address": lambda: ui.address_screen("ar"),
    "terms": lambda: ui.terms_screen("ar"),
    "menu": lambda: ui.menu_screen("ar"),
    "upload": lambda: ui.upload_screen("ar"),
    "caption": lambda: ui.caption_screen("ar"),
    "balance": lambda: ui.balance_screen(
        "ar", balance_cents=0, points=0, per_dollar=45, minimum_cents=500,
        accepted=0, rejected=0, pending=0, referrals=0, referrals_needed=3, wallet="paypal"),
    "account": lambda: ui.account_screen(
        "ar", balance_cents=0, points=0, per_dollar=45, minimum_cents=500,
        accepted=0, rejected=0, pending=0,
        tasks=[{"id": "aaaaaaaaaaaa", "kind": "upload", "status": "rejected", "reviewer_note": "جودة منخفضة"}],
        withdrawals=[{"id": 1, "amount_cents": 500, "status": "requested"}],
        wallet="paypal", address="67a498f1c6af4bc88c483a91132f22db"),
    "withdraw": lambda: ui.withdraw_screen("ar", 1000, 500),
    "help": lambda: ui.help_screen("ar"),
    "wallet_change": lambda: ui.wallet_change_screen("ar"),
    "cancelled": lambda: ui.cancelled_screen("ar"),
}


def _data(screen):
    _, keyboard = screen
    return [button.callback_data for row in keyboard.inline_keyboard for button in row]


@pytest.mark.parametrize("name", sorted(SCREENS))
def test_every_button_has_a_known_destination(name):
    for data in _data(SCREENS[name]()):
        if data.startswith("recheck:"):
            continue
        assert data in KNOWN_TARGETS, f"{name}: وجهة غير معروفة {data}"


@pytest.mark.parametrize("name", MENU_SCREENS)
def test_every_menu_screen_can_return_to_the_menu(name):
    data = _data(SCREENS[name]())
    assert "menu" in data or "back:menu" in data, f"{name}: لا طريق رجوع للقائمة"


@pytest.mark.parametrize("name", [s for s in WIZARD_SCREENS if s != "language"])
def test_wizard_steps_have_back_but_not_cancel_after_registration(name):
    data = _data(SCREENS[name]())
    assert any(item.startswith("back:") for item in data), f"{name}: لا زر رجوع"
    if name != "address":
        assert "cancel" not in data, f"{name}: زر إلغاء في مسار التسجيل"


def test_post_registration_screens_do_not_offer_cancel():
    """الإلغاء في مسار ما بعد التسجيل كان يعيد المستخدم إلى شاشة التسجيل."""
    for name in MENU_SCREENS:
        assert "cancel" not in _data(SCREENS[name]()), f"{name}: زر إلغاء خطير"


def test_menu_reaches_every_main_action():
    data = _data(SCREENS["menu"]())
    for action in ("act:upload", "act:caption", "act:account", "act:balance", "act:withdraw"):
        assert action in data


def test_account_offers_wallet_change():
    data = _data(SCREENS["account"]())
    assert "act:change_wallet" in data


def test_no_share_button_anywhere():
    """زر الدعوة أُزيل من كل الشاشات."""
    for name, builder in SCREENS.items():
        assert "share" not in _data(builder()), f"{name}: ما زال زر الدعوة موجوداً"


def test_balance_shows_the_points_rate():
    text, _ = ui.balance_screen(
        "ar", balance_cents=0, points=0, per_dollar=45, minimum_cents=500,
        accepted=0, rejected=0, pending=0, referrals=0, referrals_needed=3, wallet="paypal")
    assert "45 نقطة = 1$" in text
    assert "5.00$" in text


def test_progress_bar_math():
    assert ui.progress_bar(0, 4) == "▱▱▱▱▱"
    assert ui.progress_bar(2, 4) == "▰▰▱▱▱"
    assert ui.progress_bar(4, 4) == "▰▰▰▰▰"
    assert ui.progress_bar(9, 4) == "▰▰▰▰▰"
