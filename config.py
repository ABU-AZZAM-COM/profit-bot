"""قراءة إعدادات المشروع من ملف .env دون تخزين الأسرار داخل الكود."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
API_ID = os.getenv("API_ID", "").strip()
API_HASH = os.getenv("API_HASH", "").strip()
PYROGRAM_SESSION_STRING = os.getenv("PYROGRAM_SESSION_STRING", "").strip()
FORWARD_CHAT_ID = os.getenv("FORWARD_CHAT_ID", "").strip()


def _int_setting(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


DASHBOARD_PORT = _int_setting("DASHBOARD_PORT", 8000)

# المكافآت بالسنتات: 100 سنت = 1$. القيم قابلة للتعديل من .env.
PHOTO_REWARD_CENTS = max(0, _int_setting("PHOTO_REWARD_CENTS", 25))
CAPTION_REWARD_CENTS = max(0, _int_setting("CAPTION_REWARD_CENTS", 10))
REFERRAL_REWARD_CENTS = max(0, _int_setting("REFERRAL_REWARD_CENTS", 100))
REFERRALS_PER_REWARD = max(1, _int_setting("REFERRALS_PER_REWARD", 3))
MIN_WITHDRAWAL_CENTS = max(0, _int_setting("MIN_WITHDRAWAL_CENTS", 500))

# مسارات قابلة للتجاوز حتى تعمل الاختبارات على قاعدة ووسائط مؤقتة.
DB_PATH = Path(os.getenv("HUB_DB_PATH") or (BASE_DIR / "hub.db"))
MEDIA_DIR = Path(os.getenv("HUB_MEDIA_DIR") or (BASE_DIR / "media"))


def _parse_ids(value: str) -> set[int]:
    ids = set()
    for item in value.replace(" ", "").split(","):
        if item.lstrip("-").isdigit():
            ids.add(int(item))
    return ids


OWNER_IDS = _parse_ids(os.getenv("OWNER_IDS", ""))
