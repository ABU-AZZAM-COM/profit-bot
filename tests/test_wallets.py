"""اختبارات التحقق من صحة بيانات المحفظة."""

import pytest

import wallets


def test_empty_address_is_rejected():
    assert wallets.validate("shamcash", "") == "empty"
    assert wallets.validate("paypal", "   ") == "empty"
    assert wallets.validate("google", "") == "empty"


def test_paypal_requires_a_valid_email():
    assert wallets.validate("paypal", "name@example.com") is None
    assert wallets.validate("paypal", "name@example") == "paypal_email"
    assert wallets.validate("paypal", "not-an-email") == "paypal_email"
    assert wallets.validate("paypal", "a b@example.com") == "paypal_email"


def test_google_requires_a_valid_email():
    assert wallets.validate("google", "name@gmail.com") is None
    assert wallets.validate("google", "name") == "google_email"


def test_shamcash_requires_the_account_code():
    """كود شام كاش = 32 حرفاً هكساديسيمل."""
    valid = "67a498f1c6af4bc88c483a91132f22db"
    assert wallets.validate("shamcash", valid) is None
    assert wallets.validate("shamcash", valid.upper()) is None
    assert wallets.validate("shamcash", "abc") == "shamcash_format"
    assert wallets.validate("shamcash", "0999 123 456") == "shamcash_format"
    assert wallets.validate("shamcash", valid[:-1]) == "shamcash_format"
    assert wallets.validate("shamcash", valid + "0") == "shamcash_format"
    assert wallets.validate("shamcash", "g" * 32) == "shamcash_format"


def test_shamcash_code_is_normalized_before_saving():
    code = "67A498F1 C6AF-4BC8 8C483A91 132F22DB"
    assert wallets.normalize("shamcash", code) == "67a498f1c6af4bc88c483a91132f22db"
    assert wallets.normalize("paypal", "  Name@Example.com ") == "Name@Example.com"


def test_unknown_wallet_is_accepted_as_is():
    assert wallets.validate("unknown", "anything") is None


@pytest.mark.parametrize("wallet", sorted(wallets.VALIDATORS))
def test_every_validator_handles_empty_input(wallet):
    assert wallets.validate(wallet, "") == "empty"
