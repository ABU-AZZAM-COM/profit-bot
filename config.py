"""قراءة إعدادات المشروع من ملف .env دون تخزين الأسرار داخل الكود."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
BOT_USERNAME = os.getenv("BOT_USERNAME", "").strip().lstrip("@")
API_ID = os.getenv("API_ID", "").strip()
API_HASH = os.getenv("API_HASH", "").strip()
PYROGRAM_SESSION_STRING = os.getenv("PYROGRAM_SESSION_STRING", "").strip()
FORWARD_CHAT_ID = os.getenv("FORWARD_CHAT_ID", "").strip()
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "").strip()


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

# مسارات قابلة للتجاوز حتى تعمل الاختبارات على قاعدة ووسائط مؤقتة.
DB_PATH = Path(os.getenv("HUB_DB_PATH") or (BASE_DIR / "hub.db"))
MEDIA_DIR = Path(os.getenv("HUB_MEDIA_DIR") or (BASE_DIR / "media"))

# نظام النقاط: كل 45 نقطة تساوي 1$.
POINTS_PER_DOLLAR = max(1, _int_setting("POINTS_PER_DOLLAR", 45))
# أقل حد للسحب 5$ (= 225 نقطة بالمعادلة أعلاه).
MIN_WITHDRAWAL_CENTS = max(0, _int_setting("MIN_WITHDRAWAL_CENTS", 500))
# نقاط مهمة «وصف صورة» (ت增收 عن الصورة نفسها).
CAPTION_POINTS = max(0, _int_setting("CAPTION_POINTS", 5))

# الحافز اليومي: الحد الأدنى لعدد الصور يومياً، ونسبة خصم أرباح اليوم دونه.
DAILY_MIN_IMAGES = max(0, _int_setting("DAILY_MIN_IMAGES", 3))
DAILY_PENALTY_PERCENT = max(0, min(100, _int_setting("DAILY_PENALTY_PERCENT", 35)))

# خصم الإرسال خارج القسم المخصص: 20$ = 2000 سنت.
WRONG_CATEGORY_PENALTY_CENTS = max(0, _int_setting("WRONG_CATEGORY_PENALTY_CENTS", 2000))
# حدود دقة الصورة التي تحدد النقاط (الحد الأطول بالبكسل).
HIGH_RES_EDGE = max(1, _int_setting("HIGH_RES_EDGE", 1920))
MID_RES_EDGE = max(1, _int_setting("MID_RES_EDGE", 1280))


def _parse_ids(value: str) -> set[int]:
    ids = set()
    for item in value.replace(" ", "").split(","):
        if item.lstrip("-").isdigit():
            ids.add(int(item))
    return ids


OWNER_IDS = _parse_ids(os.getenv("OWNER_IDS", ""))

# مسار لوحة التحكم المخصص (رابط سهل للهاتف محمي بكلمة سر ADMIN_TOKEN).
PANEL_SLUG = os.getenv("PANEL_SLUG", "panel").strip().strip("/") or "panel"

# النسخ الاحتياطي المشفّر: يُحفظ في فرع GitHub منفصل وفي Telegram لمنع فقدان
# بيانات المستخدمين عند إعادة نشر Render أو سكونه. لا تُكتب أي أسرار في الكود.
GITHUB_BACKUP_TOKEN = os.getenv("GITHUB_BACKUP_TOKEN", "").strip()
GITHUB_BACKUP_REPO = os.getenv("GITHUB_BACKUP_REPO", "ABU-AZZAM-COM/profit-bot").strip()
GITHUB_BACKUP_BRANCH = os.getenv("GITHUB_BACKUP_BRANCH", "db-backup").strip() or "db-backup"
MEDIA_GITHUB_BRANCH = os.getenv("MEDIA_GITHUB_BRANCH", "media-store").strip() or "media-store"
# النسخ الاحتياطية تُحفظ في GitHub افتراضياً. إرسالها إلى محادثة تيليجرام معطّل
# افتراضياً لتجنّب إزعاج المالك؛ يُفعّل فقط بضبط BACKUP_CHAT_ID صراحةً.
BACKUP_CHAT_ID = os.getenv("BACKUP_CHAT_ID", "").strip()
BACKUP_INTERVAL_SEC = max(60, _int_setting("BACKUP_INTERVAL_SEC", 3600))
BACKUP_MIN_INTERVAL_SEC = max(5, _int_setting("BACKUP_MIN_INTERVAL_SEC", 60))
BACKUP_PASSPHRASE = os.getenv("BACKUP_PASSPHRASE", "").strip() or ADMIN_TOKEN
