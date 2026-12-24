"""تهيئة بيئة الاختبار: قاعدة بيانات ووسائط مؤقتة قبل استيراد store."""

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="profit_bot_test_"))
os.environ["HUB_DB_PATH"] = str(_TMP / "test.db")
os.environ["HUB_MEDIA_DIR"] = str(_TMP / "media")

import pytest  # noqa: E402

import store  # noqa: E402

_TABLES = (
    "messages",
    "commands",
    "users",
    "tasks",
    "stock_images",
    "withdrawals",
    "access_codes",
    "chat_state",
    "admin_actions",
    "notifications",
    "referral_links",
)


@pytest.fixture(autouse=True)
def clean_tables():
    """يبقي الجداول فارغة بين كل حالة اختبار."""
    yield
    with store.connect() as connection:
        for table in _TABLES:
            connection.execute(f"DELETE FROM {table}")
