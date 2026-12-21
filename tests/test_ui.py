"""اختبارات الواجهة: التوطين، بنية الأزرار، وعدم وجود زر بلا معالج."""

import re
import string

import pytest

import bot_adapter
import ui
from i18n import T, tr

ARABIC = re.compile(r"[\u0600-\u06FF]")

SCREENS = {
    "start": lambda lang: ui.start_screen(lang),
    "language": lambda lang: ui.language_screen(lang),
    "wallet": lambda lang: ui.wallet_screen(lang),
    "address": lambda lang: ui.address_screen(lang),
    "terms": lambda lang: ui.terms_screen(lang),
    "menu": lambda lang: ui.menu_screen(lang),
    "upload": lambda lang: ui.upload_screen(lang),
    "caption": lambda lang: ui.caption_screen(lang),
    "withdraw": lambda lang: ui.withdraw_screen(lang, 1000, 500),
    "balance": lambda lang: ui.balance_screen(
        lang,
        balance_cents=1000,
        points=120,
        per_dollar=12,
        minimum_cents=500,
        accepted=1,
        rejected=0,
        pending=2,
        referrals=1,
        referrals_needed=3,
        wallet="paypal",
    ),
    "account": lambda lang: ui.account_screen(
        lang,
        balance_cents=1000,
        points=120,
        per_dollar=12,
        minimum_cents=500,
        accepted=1,
        rejected=0,
        pending=2,
        tasks=[{"id": "abcdef1234", "kind": "upload", "status": "pending", "reviewer_note": ""}],
        withdrawals=[{"id": 1, "amount_cents": 500, "status": "requested"}],
        wallet="paypal",
        address="67a498f1c6af4bc88c483a91132f22db",
        daily_usage=["🌿 منظر طبيعي: 2"],
    ),
    "cancelled": lambda lang: ui.cancelled_screen(lang),
}


def _buttons(keyboard):
    return [button for row in keyboard.inline_keyboard for button in row]


def _handler_patterns():
    """كل الأنماط التي يستقبلها البوت (نقاط الدخول + كل الحالات)."""
    conversation = bot_adapter.build_application().handlers[0][0]
    patterns = []
    for handler in list(conversation.entry_points):
        patterns.extend(getattr(handler, "commands", []) or [])
    for handlers in conversation.states.values():
        for handler in handlers:
            pattern = getattr(handler, "pattern", None)
            if pattern:
                patterns.append(pattern)
    return patterns


def test_every_button_has_a_handler():
    """لا يجوز وجود callback_data بلا معالج — هذا ما فعله أزرار «السابق» القديمة."""
    patterns = [re.compile(p) if isinstance(p, str) else p for p in _handler_patterns()]
    checked = 0
    for name, builder in SCREENS.items():
        for lang in ("ar", "en"):
            _, keyboard = builder(lang)
            for button in _buttons(keyboard):
                data = button.callback_data or ""
                assert data, f"زر بلا callback_data في شاشة {name}"
                assert any(pattern.match(data) for pattern in patterns), (
                    f"زر ميت في شاشة {name}: {data}"
                )
                checked += 1
    assert checked >= 30


def test_wizard_back_targets_are_known_steps():
    known = set(ui.WIZARD_STEPS) | {"menu"}
    for lang in ("ar", "en"):
        for builder in (ui.wallet_screen, ui.address_screen, ui.terms_screen):
            _, keyboard = builder(lang)
            for button in _buttons(keyboard):
                if (button.callback_data or "").startswith("back:"):
                    assert button.callback_data.split(":", 1)[1] in known


def test_english_buttons_are_english():
    for name, builder in SCREENS.items():
        _, keyboard = builder("en")
        for button in _buttons(keyboard):
            if button.callback_data == "lang:ar":
                continue  # اسم اللغة العربية يظهر في شاشة English بقصد
            assert not ARABIC.search(button.text or ""), f"{name}: {button.text!r}"


def test_arabic_buttons_are_arabic():
    for name, builder in SCREENS.items():
        _, keyboard = builder("ar")
        for button in _buttons(keyboard):
            if button.callback_data in {"wallet:paypal"}:
                continue  # PayPal اسم علامة تجارية
            if button.callback_data == "lang:en":
                continue  # خيار الإنجليزية يظهر كما هو في الواجهة العربية
            assert ARABIC.search(button.text or "") or "↩️" in (button.text or ""), (
                f"{name}: {button.text!r}"
            )


def test_welcome_pitch_covers_the_promise():
    """الترحيب يوضّح: الانضمام لعالم help AI، المال، والحذف خلال يومين."""
    text, keyboard = ui.start_screen("ar")
    assert "ملايين" in text
    assert "الذكاء الاصطناعي" in text
    assert "💰" in text
    assert "يومين" in text
    assert "موافق" in text
    buttons = _buttons(keyboard)
    assert len(buttons) == 1
    assert buttons[0].text.startswith("✅"), "الزر يجب أن يبدأ بعلامة الصح (أخضر)"
    assert "موافق وابدأ" in buttons[0].text


def test_terms_mention_the_two_day_deletion():
    assert "يومين" in T["ar"]["terms_body"]
    assert "two days" in T["en"]["terms_body"]


def test_menu_is_a_two_column_grid_with_withdraw_row():
    _, keyboard = ui.menu_screen("ar")
    rows = keyboard.inline_keyboard
    assert len(rows) == 4
    assert len(rows[0]) == 2 and len(rows[1]) == 2
    assert len(rows[2]) == 1
    data = [button.callback_data for button in _buttons(keyboard)]
    assert data[:5] == [
        "act:upload",
        "act:caption",
        "act:account",
        "act:balance",
        "act:withdraw",
    ]


def test_wallet_buttons_cover_all_wallets():
    _, keyboard = ui.wallet_screen("en")
    data = [button.callback_data for button in _buttons(keyboard)]
    for key, _, _ in ui.WALLETS:
        assert f"wallet:{key}" in data


def test_first_step_has_no_back_button():
    _, keyboard = ui.language_screen("ar")
    assert not any(
        (button.callback_data or "").startswith("back:") for button in _buttons(keyboard)
    )


def test_each_wizard_step_has_a_way_back():
    for builder in (ui.wallet_screen, ui.address_screen, ui.terms_screen):
        _, keyboard = builder("ar")
        assert any(
            (button.callback_data or "").startswith("back:") for button in _buttons(keyboard)
        )


def test_step_label_shows_position():
    assert "1/4" in ui.step_label("ar", "language")
    assert "4/4" in ui.step_label("en", "terms")


def test_translation_keys_match_between_languages():
    assert set(T["ar"]) == set(T["en"])


def test_translation_placeholders_match():
    for key in T["ar"]:
        ar_fields = {name for _, name, _, _ in string.Formatter().parse(T["ar"][key]) if name}
        en_fields = {name for _, name, _, _ in string.Formatter().parse(T["en"][key]) if name}
        assert ar_fields == en_fields, key
