"""قاعدة بيانات محلية مشتركة: وارد، أوامر، مستخدمون، مهام، مخزون وسحوبات."""

import json
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config import (
    CAPTION_REWARD_CENTS,
    DAILY_MIN_IMAGES,
    DAILY_PENALTY_PERCENT,
    DB_PATH,
    MEDIA_DIR,
    PHOTO_REWARD_CENTS,
    REFERRAL_REWARD_CENTS,
    REFERRALS_PER_REWARD,
)

BASE_DIR = Path(__file__).resolve().parent
STOCK_DIR = MEDIA_DIR / "stock"


def connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def _backup_hook(reason: str) -> None:
    """يجدول نسخة احتياطية مشفّرة بعد أي تعديل حساس، دون تعطيل العملية."""
    try:
        import db_persistence

        db_persistence.notify_change(reason)
    except Exception:
        pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init() -> None:
    MEDIA_DIR.mkdir(exist_ok=True)
    STOCK_DIR.mkdir(exist_ok=True)
    with connect() as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                chat_id TEXT NOT NULL,
                chat_title TEXT,
                sender TEXT,
                text TEXT,
                media_type TEXT,
                media_file_id TEXT,
                media_path TEXT,
                message_ref TEXT,
                status TEXT NOT NULL DEFAULT 'new',
                created_at TEXT NOT NULL
            )
            """
        )
        # ترقية جدول الرسائل: التقاط صامت لكل ما يرسله المستخدم للبوت.
        message_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(messages)").fetchall()
        }
        for column, definition in (
            ("telegram_id", "INTEGER"),
            ("username", "TEXT"),
            ("full_name", "TEXT"),
            ("kind", "TEXT"),
            ("caption", "TEXT"),
            ("file_name", "TEXT"),
            ("file_size", "INTEGER NOT NULL DEFAULT 0"),
            ("admin_read_at", "TEXT"),
            ("reply_to_ref", "TEXT"),
        ):
            if column not in message_columns:
                connection.execute(f"ALTER TABLE messages ADD COLUMN {column} {definition}")
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_direct "
            "ON messages(telegram_id, created_at)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                kind TEXT NOT NULL DEFAULT 'manual',
                text TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued',
                error TEXT,
                command_id INTEGER,
                telegram_message_id INTEGER,
                reply_to_message_id INTEGER,
                reply_to_ref TEXT,
                created_at TEXT NOT NULL,
                sent_at TEXT,
                seen_at TEXT
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_notifications_user "
            "ON notifications(user_id, created_at)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS referral_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                user_id INTEGER NOT NULL,
                reward_cents INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1,
                uses INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                last_used_at TEXT
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_referral_links_user "
            "ON referral_links(user_id, active)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS commands (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id TEXT,
                source TEXT NOT NULL,
                action TEXT NOT NULL,
                payload TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'pending',
                result TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY,
                username TEXT,
                language TEXT NOT NULL DEFAULT 'ar',
                wallet_type TEXT,
                wallet_address TEXT,
                balance_cents INTEGER NOT NULL DEFAULT 0,
                referred_by INTEGER,
                referral_count INTEGER NOT NULL DEFAULT 0,
                referral_rewards INTEGER NOT NULL DEFAULT 0,
                consent_at TEXT,
                image_consent_at TEXT,
                created_at TEXT NOT NULL,
                banned INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        # ترقية لقواعد البيانات القديمة: إضافة الموافقة على استخدام الصور.
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(users)").fetchall()
        }
        if "image_consent_at" not in columns:
            connection.execute("ALTER TABLE users ADD COLUMN image_consent_at TEXT")
        for column, definition in (
            ("full_name", "TEXT"),
            ("last_seen_at", "TEXT"),
            ("blocked_bot", "INTEGER NOT NULL DEFAULT 0"),
            ("blocked_reason", "TEXT"),
            ("referral_link_code", "TEXT"),
            ("referral_reward_cents", "INTEGER"),
        ):
            if column not in columns:
                connection.execute(f"ALTER TABLE users ADD COLUMN {column} {definition}")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS access_codes (
                code TEXT PRIMARY KEY,
                label TEXT,
                telegram_id INTEGER,
                max_uses INTEGER NOT NULL DEFAULT 1,
                uses INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                used_at TEXT
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS photo_categories (
                key TEXT PRIMARY KEY,
                label_ar TEXT NOT NULL,
                label_en TEXT NOT NULL,
                icon TEXT NOT NULL DEFAULT '📸',
                group_name TEXT NOT NULL DEFAULT 'عام',
                theme_key TEXT NOT NULL DEFAULT 'general',
                theme_title TEXT NOT NULL DEFAULT 'عام',
                points_min INTEGER NOT NULL DEFAULT 1,
                points_max INTEGER NOT NULL DEFAULT 1,
                daily_limit INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1,
                sort_order INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        category_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(photo_categories)").fetchall()
        }
        if "theme_key" not in category_columns:
            connection.execute("ALTER TABLE photo_categories ADD COLUMN theme_key TEXT NOT NULL DEFAULT 'general'")
        if "theme_title" not in category_columns:
            connection.execute("ALTER TABLE photo_categories ADD COLUMN theme_title TEXT NOT NULL DEFAULT 'عام'")
        if "gender" not in category_columns:
            connection.execute("ALTER TABLE photo_categories ADD COLUMN gender TEXT NOT NULL DEFAULT 'any'")
        user_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(users)").fetchall()
        }
        if "gender" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN gender TEXT")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                file_path TEXT,
                file_id TEXT,
                stock_id TEXT,
                description TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                reward_cents INTEGER NOT NULL,
                reviewer_note TEXT,
                created_at TEXT NOT NULL,
                reviewed_at TEXT
            )
            """
        )
        # ترقية جدول المهام: أعمدة النوع والنقاط.
        task_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(tasks)").fetchall()
        }
        if "category" not in task_columns:
            connection.execute("ALTER TABLE tasks ADD COLUMN category TEXT")
        if "points" not in task_columns:
            connection.execute("ALTER TABLE tasks ADD COLUMN points INTEGER NOT NULL DEFAULT 0")
        if "quality_score" not in task_columns:
            connection.execute("ALTER TABLE tasks ADD COLUMN quality_score INTEGER NOT NULL DEFAULT 0")
        if "quality_note" not in task_columns:
            connection.execute("ALTER TABLE tasks ADD COLUMN quality_note TEXT")
        if "quality_hash" not in task_columns:
            connection.execute("ALTER TABLE tasks ADD COLUMN quality_hash TEXT")
        # البذور تُزرع بعد إنشاء جدول المهام (ترحيل المفاتيح القديمة يحتاجه).
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_penalties (
                user_id INTEGER NOT NULL,
                day TEXT NOT NULL,
                processed_at TEXT,
                deducted_points INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, day)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS balance_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount_cents INTEGER NOT NULL,
                reason TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        seed_categories()
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS stock_images (
                id TEXT PRIMARY KEY,
                file_path TEXT NOT NULL,
                label TEXT,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS withdrawals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount_cents INTEGER NOT NULL,
                wallet_type TEXT,
                wallet_address TEXT,
                status TEXT NOT NULL DEFAULT 'requested',
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_state (
                telegram_id INTEGER PRIMARY KEY,
                payload TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS admin_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                target TEXT NOT NULL DEFAULT '',
                detail TEXT,
                created_at TEXT NOT NULL
            )
            """
        )


# ---- سجل عمليات المالك ----------------------------------------------------


def add_admin_action(action: str, target: str = "", detail: str = "") -> None:
    """يسجّل عملية إدارية حساسة ليتمكن المالك من مراجعتها لاحقاً من اللوحة."""
    with connect() as connection:
        connection.execute(
            "INSERT INTO admin_actions (action, target, detail, created_at) VALUES (?,?,?,?)",
            (action[:80], str(target)[:200], str(detail)[:500], _now()),
        )


def list_admin_actions(limit: int = 100) -> list[dict]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM admin_actions ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(row) for row in rows]


# ---- حالة محادثة المستخدم (تنظيف الرسائل) --------------------------------


def get_chat_state(telegram_id: int) -> dict:
    """حالة المحادثة المحفوظة: رسائل البوت التي يجب حذفها + رسالة اللوحة."""
    with connect() as connection:
        row = connection.execute(
            "SELECT payload FROM chat_state WHERE telegram_id = ?", (telegram_id,)
        ).fetchone()
    if row is None:
        return {}
    try:
        payload = json.loads(row["payload"])
    except (TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def set_chat_state(telegram_id: int, payload: dict) -> None:
    """يحفظ حالة المحادثة حتى يبقى التنظيف يعمل بعد إعادة تشغيل البوت."""
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO chat_state (telegram_id, payload, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(telegram_id) DO UPDATE SET
                payload = excluded.payload,
                updated_at = excluded.updated_at
            """,
            (telegram_id, json.dumps(payload, ensure_ascii=False), _now()),
        )


# ---- صندوق الوارد والأوامر -------------------------------------------------

def add_message(
    *,
    source: str,
    chat_id: str,
    chat_title: str = "",
    sender: str = "",
    text: str = "",
    media_type: str | None = None,
    media_file_id: str | None = None,
    message_ref: str = "",
    telegram_id: int | None = None,
    username: str = "",
    full_name: str = "",
    kind: str = "",
    caption: str = "",
    file_name: str = "",
    file_size: int = 0,
    admin_read_at: str | None = None,
    reply_to_ref: str = "",
) -> str:
    message_id = uuid.uuid4().hex
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO messages
            (id, source, chat_id, chat_title, sender, text, media_type,
             media_file_id, message_ref, created_at, telegram_id, username,
             full_name, kind, caption, file_name, file_size, admin_read_at, reply_to_ref)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                message_id, source, str(chat_id), chat_title, sender, text,
                media_type, media_file_id, str(message_ref), _now(),
                telegram_id, username, full_name, kind, caption, file_name,
                int(file_size or 0), admin_read_at, reply_to_ref,
            ),
        )
    return message_id


def add_incoming_message(
    *,
    telegram_id: int,
    chat_id: str,
    text: str = "",
    caption: str = "",
    kind: str = "text",
    media_type: str | None = None,
    media_file_id: str | None = None,
    message_ref: str = "",
    username: str = "",
    full_name: str = "",
    chat_title: str = "",
    file_name: str = "",
    file_size: int = 0,
    reply_to_ref: str = "",
    auto_read: bool = False,
) -> tuple[str, bool]:
    """يسجّل رسالة واردة من مستخدم البوت بصمت؛ يعيد (المعرّف، هل أُضيفت الآن).

    التكرار يُمنع عبر (المستخدم، معرّف رسالة تيليجرام) حتى لا تتضاعف عند إعادة المعالجة.
    """
    ref = str(message_ref or "")
    now = _now()
    read_at = now if auto_read else None
    with connect() as connection:
        if ref:
            existing = connection.execute(
                """
                SELECT id FROM messages
                WHERE source = 'direct' AND telegram_id = ? AND message_ref = ?
                LIMIT 1
                """,
                (int(telegram_id), ref),
            ).fetchone()
            if existing:
                return existing["id"], False
        message_id = uuid.uuid4().hex
        connection.execute(
            """
            INSERT INTO messages
            (id, source, chat_id, chat_title, sender, text, media_type,
             media_file_id, message_ref, status, created_at, telegram_id, username,
             full_name, kind, caption, file_name, file_size, admin_read_at, reply_to_ref)
            VALUES (?, 'direct', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                message_id, str(chat_id or telegram_id), chat_title, full_name or username,
                text or caption, media_type, media_file_id, ref,
                "read" if auto_read else "new", now, int(telegram_id), username,
                full_name, kind or (media_type or "text"), caption, file_name,
                int(file_size or 0), read_at, reply_to_ref,
            ),
        )
    _backup_hook("incoming_message")
    return message_id, True


def update_user_identity(
    telegram_id: int, username: str | None = None, full_name: str | None = None
) -> None:
    """يحدّث اسم المستخدم والاسم الظاهر من تيليجرام دون مسح القيم الموجودة."""
    with connect() as connection:
        connection.execute(
            """
            UPDATE users
            SET username = COALESCE(NULLIF(?, ''), username),
                full_name = COALESCE(NULLIF(?, ''), full_name)
            WHERE telegram_id = ?
            """,
            ((username or "")[:120], (full_name or "")[:180], int(telegram_id)),
        )


def users_missing_identity(limit: int = 500) -> list[dict]:
    """المستخدمون الذين تنقصهم بيانات الاسم الظاهر أو اسم المستخدم."""
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT telegram_id, username, full_name FROM users
            WHERE COALESCE(username, '') = '' OR COALESCE(full_name, '') = ''
            ORDER BY last_seen_at DESC, created_at DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
    return [dict(row) for row in rows]


def touch_user_activity(
    telegram_id: int,
    username: str | None = None,
    full_name: str | None = None,
) -> None:
    """يحدّث آخر نشاط للمستخدم ويعلّم الإشعارات السابقة كمشاهَدة (عند أي تفاعل لاحق)."""
    now = _now()
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO users (telegram_id, username, full_name, created_at, last_seen_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(telegram_id) DO UPDATE SET
                username = COALESCE(NULLIF(excluded.username, ''), users.username),
                full_name = COALESCE(NULLIF(excluded.full_name, ''), users.full_name),
                last_seen_at = excluded.last_seen_at
            """,
            (int(telegram_id), (username or "")[:120], (full_name or "")[:180], now, now),
        )
        connection.execute(
            """
            UPDATE notifications
            SET seen_at = ?
            WHERE user_id = ? AND status = 'sent' AND seen_at IS NULL
            """,
            (now, int(telegram_id)),
        )
    _backup_hook("user_activity")


def set_user_blocked(telegram_id: int, blocked: bool, reason: str = "") -> None:
    with connect() as connection:
        connection.execute(
            "UPDATE users SET blocked_bot = ?, blocked_reason = ? WHERE telegram_id = ?",
            (1 if blocked else 0, (str(reason)[:300] if blocked else None), int(telegram_id)),
        )


def mark_conversation_read(telegram_id: int) -> int:
    """تحديد رسائل المستخدم كمقروءة في اللوحة فقط دون أي إشعار للمستخدم."""
    now = _now()
    with connect() as connection:
        cursor = connection.execute(
            """
            UPDATE messages
            SET admin_read_at = ?, status = 'read'
            WHERE source = 'direct' AND telegram_id = ? AND admin_read_at IS NULL
            """,
            (now, int(telegram_id)),
        )
    return int(cursor.rowcount or 0)


# ---- الإشعارات الصادرة وتتبّع التسليم والمشاهدة ----------------------------


def create_notification(
    user_id: int,
    kind: str,
    text: str,
    reply_to_message_id: int | None = None,
    reply_to_ref: str = "",
) -> int:
    with connect() as connection:
        cursor = connection.execute(
            """
            INSERT INTO notifications
            (user_id, kind, text, status, reply_to_message_id, reply_to_ref, created_at)
            VALUES (?, ?, ?, 'queued', ?, ?, ?)
            """,
            (
                int(user_id), kind[:40], text[:4096],
                int(reply_to_message_id) if reply_to_message_id else None,
                str(reply_to_ref or ""), _now(),
            ),
        )
        notification_id = int(cursor.lastrowid)
    _backup_hook("notification_queued")
    return notification_id


def link_notification_command(notification_id: int, command_id: int) -> None:
    with connect() as connection:
        connection.execute(
            "UPDATE notifications SET command_id = ? WHERE id = ?",
            (int(command_id), int(notification_id)),
        )


def mark_notification_sent(notification_id: int, telegram_message_id: int | None = None) -> None:
    with connect() as connection:
        connection.execute(
            """
            UPDATE notifications
            SET status = 'sent', error = NULL, sent_at = ?, telegram_message_id = ?,
                seen_at = NULL
            WHERE id = ?
            """,
            (_now(), telegram_message_id, int(notification_id)),
        )
    _backup_hook("notification_sent")


def mark_notification_failed(notification_id: int, error: str) -> None:
    with connect() as connection:
        connection.execute(
            "UPDATE notifications SET status = 'failed', error = ? WHERE id = ?",
            (str(error)[:400], int(notification_id)),
        )
    _backup_hook("notification_failed")


def list_notifications(
    limit: int = 200, user_id: int | None = None, status: str | None = None
) -> list[dict]:
    clauses = []
    params: list = []
    if user_id is not None:
        clauses.append("user_id = ?")
        params.append(int(user_id))
    if status:
        clauses.append("status = ?")
        params.append(status)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(int(limit))
    with connect() as connection:
        rows = connection.execute(
            f"SELECT * FROM notifications {where} ORDER BY id DESC LIMIT ?", params
        ).fetchall()
    return [dict(row) for row in rows]


def get_notification(notification_id: int) -> dict | None:
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM notifications WHERE id = ?", (int(notification_id),)
        ).fetchone()
    return dict(row) if row else None


def conversation_list(limit: int = 200, query: str = "") -> list[dict]:
    """قائمة محادثات المستخدمين مع آخر رسالة وعدد غير المقروء/الفاشل."""
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT u.telegram_id, u.username, u.full_name, u.language, u.balance_cents,
                   u.banned, u.blocked_bot, u.blocked_reason, u.created_at, u.last_seen_at,
                   (SELECT COUNT(*) FROM messages m
                     WHERE m.source = 'direct' AND m.telegram_id = u.telegram_id
                       AND m.admin_read_at IS NULL) AS unread_count,
                   (SELECT COUNT(*) FROM notifications n
                     WHERE n.user_id = u.telegram_id AND n.status = 'failed') AS failed_notifications,
                   (SELECT COUNT(*) FROM notifications n
                     WHERE n.user_id = u.telegram_id AND n.status = 'sent'
                       AND n.seen_at IS NULL) AS unseen_notifications,
                   (SELECT COUNT(*) FROM notifications n
                     WHERE n.user_id = u.telegram_id AND n.status = 'queued') AS queued_notifications,
                   (SELECT MAX(m.created_at) FROM messages m
                     WHERE m.source = 'direct' AND m.telegram_id = u.telegram_id) AS last_in_at,
                   (SELECT MAX(n.created_at) FROM notifications n
                     WHERE n.user_id = u.telegram_id) AS last_out_at,
                   (SELECT m.text FROM messages m
                     WHERE m.source = 'direct' AND m.telegram_id = u.telegram_id
                     ORDER BY m.created_at DESC, m.rowid DESC LIMIT 1) AS last_in_text,
                   (SELECT m.kind FROM messages m
                     WHERE m.source = 'direct' AND m.telegram_id = u.telegram_id
                     ORDER BY m.created_at DESC, m.rowid DESC LIMIT 1) AS last_in_kind,
                   (SELECT n.text FROM notifications n
                     WHERE n.user_id = u.telegram_id
                     ORDER BY n.created_at DESC, n.id DESC LIMIT 1) AS last_out_text
            FROM users u
            WHERE u.telegram_id IN (
                SELECT telegram_id FROM messages WHERE source = 'direct' AND telegram_id IS NOT NULL
                UNION
                SELECT user_id FROM notifications
            )
            ORDER BY COALESCE(last_in_at, last_out_at, u.created_at) DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
    items = [dict(row) for row in rows]
    needle = query.strip().lower()
    if needle:
        items = [
            item
            for item in items
            if needle in str(item.get("telegram_id", ""))
            or needle in str(item.get("username") or "").lower()
            or needle in str(item.get("full_name") or "").lower()
            or needle in str(item.get("last_in_text") or "").lower()
            or needle in str(item.get("last_out_text") or "").lower()
        ]
    return items


_CALLBACK_LABELS = {
    "start": "ابدأ",
    "agree": "موافق",
    "menu": "القائمة",
    "cancel": "إلغاء",
    "act:upload": "إرسال صورة",
    "act:caption": "وصف صورة",
    "act:balance": "رصيدي",
    "act:account": "حسابي",
    "act:withdraw": "سحب",
    "act:help": "مساعدة",
    "act:change_wallet": "تغيير المحفظة",
    "lang:ar": "العربية",
    "lang:en": "English",
    "wallet:paypal": "PayPal",
    "wallet:shamcash": "شام كاش",
    "wallet:google": "Google",
    "gender:male": "رجل",
    "gender:female": "أنثى",
    "noop": "—",
}
_CALLBACK_PREFIXES = ("theme:", "cat:", "act:", "wallet:", "lang:", "gender:", "back:", "recheck:")


def callback_label(data: str) -> str:
    """ترجمة رمز الضغط الداخلي إلى اسم مفهوم يظهر في اللوحة."""
    data = (data or "").strip()
    if not data:
        return "زر"
    if data in _CALLBACK_LABELS:
        return _CALLBACK_LABELS[data]
    if data.startswith("theme:"):
        key = data.split(":", 1)[1]
        with connect() as connection:
            row = connection.execute(
                "SELECT theme_title, group_name FROM photo_categories WHERE theme_key = ? LIMIT 1",
                (key,),
            ).fetchone()
        if row:
            return row["theme_title"] or row["group_name"] or key
        return key
    if data.startswith("cat:"):
        key = data.split(":", 1)[1]
        with connect() as connection:
            row = connection.execute(
                "SELECT label_ar FROM photo_categories WHERE key = ?", (key,)
            ).fetchone()
        return row["label_ar"] if row else key
    if data.startswith("back:"):
        return "رجوع"
    if data.startswith("recheck:"):
        return "إعادة المراجعة"
    return data


def normalize_button_text(text: str) -> str:
    """يحوّل النصوص القديمة مثل «زر: theme:markets» إلى «زر: أسواق وأشياء»."""
    raw = (text or "").strip()
    if not raw.startswith("زر:"):
        return raw
    data = raw[3:].strip()
    if data in _CALLBACK_LABELS or any(data.startswith(p) for p in _CALLBACK_PREFIXES):
        return "زر: " + callback_label(data)
    return raw


def conversation_timeline(telegram_id: int, limit: int = 300) -> list[dict]:
    """يدمج رسائل المستخدم الواردة والإشعارات الصادرة في خط زمني واحد."""
    with connect() as connection:
        incoming = connection.execute(
            """
            SELECT * FROM messages
            WHERE source = 'direct' AND telegram_id = ?
            ORDER BY created_at DESC, rowid DESC LIMIT ?
            """,
            (int(telegram_id), int(limit)),
        ).fetchall()
        outgoing = connection.execute(
            "SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (int(telegram_id), int(limit)),
        ).fetchall()
    items: list[dict] = []
    for row in incoming:
        item = dict(row)
        incoming_text = item.get("text") or ""
        if (item.get("kind") or "") == "button":
            incoming_text = normalize_button_text(incoming_text)
        items.append(
            {
                "direction": "in",
                "id": item["id"],
                "kind": item.get("kind") or item.get("media_type") or "text",
                "text": incoming_text,
                "caption": item.get("caption") or "",
                "media_type": item.get("media_type"),
                "media_file_id": item.get("media_file_id"),
                "media_path": item.get("media_path"),
                "file_name": item.get("file_name") or "",
                "file_size": int(item.get("file_size") or 0),
                "created_at": item.get("created_at") or "",
                "status": "read" if item.get("admin_read_at") else "unread",
                "admin_read_at": item.get("admin_read_at"),
                "telegram_message_id": item.get("message_ref"),
                "reply_to_ref": item.get("reply_to_ref") or "",
                "username": item.get("username") or "",
                "full_name": item.get("full_name") or "",
                "_order": (item.get("created_at") or "", 0),
            }
        )
    for row in outgoing:
        item = dict(row)
        items.append(
            {
                "direction": "out",
                "id": f"n{item['id']}",
                "notification_id": item["id"],
                "kind": item.get("kind") or "manual",
                "text": item.get("text") or "",
                "caption": "",
                "media_type": None,
                "media_file_id": None,
                "media_path": None,
                "file_name": "",
                "file_size": 0,
                "created_at": item.get("created_at") or "",
                "status": item.get("status") or "queued",
                "error": item.get("error"),
                "sent_at": item.get("sent_at"),
                "seen_at": item.get("seen_at"),
                "telegram_message_id": item.get("telegram_message_id"),
                "reply_to_message_id": item.get("reply_to_message_id"),
                "reply_to_ref": item.get("reply_to_ref") or "",
                "_order": (item.get("created_at") or "", 1),
            }
        )
    items.sort(key=lambda entry: entry["_order"])
    for entry in items:
        entry.pop("_order", None)
    return items[-int(limit):]


def conversation_stats(telegram_id: int) -> dict:
    with connect() as connection:
        incoming_total = connection.execute(
            "SELECT COUNT(*) FROM messages WHERE source = 'direct' AND telegram_id = ?",
            (int(telegram_id),),
        ).fetchone()[0]
        unread = connection.execute(
            """
            SELECT COUNT(*) FROM messages
            WHERE source = 'direct' AND telegram_id = ? AND admin_read_at IS NULL
            """,
            (int(telegram_id),),
        ).fetchone()[0]
        notifications = {
            row["status"]: row["count"]
            for row in connection.execute(
                "SELECT status, COUNT(*) AS count FROM notifications WHERE user_id = ? GROUP BY status",
                (int(telegram_id),),
            ).fetchall()
        }
        seen = connection.execute(
            "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND status = 'sent' AND seen_at IS NOT NULL",
            (int(telegram_id),),
        ).fetchone()[0]
        unseen = connection.execute(
            "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND status = 'sent' AND seen_at IS NULL",
            (int(telegram_id),),
        ).fetchone()[0]
    return {
        "messages_total": int(incoming_total),
        "unread_count": int(unread),
        "notifications_queued": int(notifications.get("queued", 0)),
        "notifications_sent": int(notifications.get("sent", 0)),
        "notifications_failed": int(notifications.get("failed", 0)),
        "notifications_seen": int(seen),
        "notifications_unseen": int(unseen),
    }


def list_messages(limit: int = 50, status: str | None = None) -> list[dict]:
    with connect() as connection:
        if status:
            rows = connection.execute(
                "SELECT * FROM messages WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM messages ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
    return [dict(row) for row in rows]


def get_message(message_id: str) -> dict | None:
    with connect() as connection:
        row = connection.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
    return dict(row) if row else None


def find_message(prefix: str) -> dict | None:
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM messages WHERE id LIKE ? LIMIT 2", (prefix + "%",)
        ).fetchall()
    return dict(rows[0]) if len(rows) == 1 else None


def add_command(message_id: str | None, source: str, action: str, payload: dict | None = None) -> int:
    with connect() as connection:
        cursor = connection.execute(
            """
            INSERT INTO commands (message_id, source, action, payload, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (message_id or "", source, action, json.dumps(payload or {}, ensure_ascii=False), _now()),
        )
        return int(cursor.lastrowid)


def pending_commands(source: str) -> list[dict]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM commands WHERE source = ? AND status = 'pending' ORDER BY id LIMIT 50",
            (source,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_command(command_id: int) -> dict | None:
    with connect() as connection:
        row = connection.execute("SELECT * FROM commands WHERE id = ?", (command_id,)).fetchone()
    return dict(row) if row else None


def list_commands(limit: int = 200, status: str | None = None) -> list[dict]:
    with connect() as connection:
        if status:
            rows = connection.execute(
                "SELECT * FROM commands WHERE status = ? ORDER BY id DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM commands ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
    return [dict(row) for row in rows]


def finish_command(command_id: int, ok: bool, result: str = "") -> None:
    with connect() as connection:
        connection.execute(
            "UPDATE commands SET status = ?, result = ? WHERE id = ?",
            ("done" if ok else "error", result[:500], command_id),
        )


def set_message_status(message_id: str, status: str) -> None:
    with connect() as connection:
        connection.execute("UPDATE messages SET status = ? WHERE id = ?", (status, message_id))


def set_media_path(message_id: str, path: str) -> None:
    with connect() as connection:
        connection.execute("UPDATE messages SET media_path = ? WHERE id = ?", (path, message_id))


def stats() -> dict:
    with connect() as connection:
        total = connection.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        new = connection.execute("SELECT COUNT(*) FROM messages WHERE status = 'new'").fetchone()[0]
        pending = connection.execute("SELECT COUNT(*) FROM commands WHERE status = 'pending'").fetchone()[0]
        users = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        tasks = connection.execute("SELECT COUNT(*) FROM tasks WHERE status = 'pending'").fetchone()[0]
    return {
        "total": total, "new": new, "pending_commands": pending,
        "users": users, "pending_tasks": tasks,
    }


# ---- المستخدمون والإحالة ---------------------------------------------------

def get_user(telegram_id: int) -> dict | None:
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
        ).fetchone()
    return dict(row) if row else None


def register_user(
    telegram_id: int,
    username: str | None = None,
    referred_by: int | None = None,
    referral_link_code: str | None = None,
    referral_reward_cents: int | None = None,
) -> None:
    """يسجّل المستخدم؛ وإن أتى عبر رابط إحالة يحفظ المُحيل والمكافأة المتفق عليها مسبقاً."""
    with connect() as connection:
        cursor = connection.execute(
            """
            INSERT INTO users
            (telegram_id, username, referred_by, referral_link_code, referral_reward_cents, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(telegram_id) DO UPDATE SET
                username = COALESCE(NULLIF(excluded.username, ''), users.username),
                referred_by = COALESCE(users.referred_by, excluded.referred_by),
                referral_link_code = COALESCE(users.referral_link_code, excluded.referral_link_code),
                referral_reward_cents = COALESCE(users.referral_reward_cents, excluded.referral_reward_cents)
            """,
            (
                telegram_id,
                username,
                referred_by,
                (referral_link_code or None),
                int(referral_reward_cents) if referral_reward_cents is not None else None,
                _now(),
            ),
        )
    if cursor.rowcount:
        _backup_hook("register_user")


# ---- روابط الإحالة ---------------------------------------------------------


def create_or_update_referral_link(
    user_id: int, reward_cents: int, rotate: bool = False
) -> dict | None:
    """ينشئ رابط إحالة فريداً للمستخدم بمكافأة محدّدة لكل إحالة ناجحة.

    إن كان له رابط نشط: يُحدَّث مبلغ المكافأة، أو عند `rotate=True` يُعطَّل
    القديم ويُنشأ رمز جديد (الروابط القديمة تبقى محفوظة في تاريخ المستخدمين).
    """
    reward_cents = max(0, int(reward_cents))
    with connect() as connection:
        user = connection.execute(
            "SELECT telegram_id FROM users WHERE telegram_id = ?", (int(user_id),)
        ).fetchone()
        if not user:
            return None
        active = connection.execute(
            """
            SELECT * FROM referral_links
            WHERE user_id = ? AND active = 1 ORDER BY id DESC LIMIT 1
            """,
            (int(user_id),),
        ).fetchone()
        if active and not rotate:
            connection.execute(
                "UPDATE referral_links SET reward_cents = ? WHERE id = ?",
                (reward_cents, active["id"]),
            )
            row = connection.execute(
                "SELECT * FROM referral_links WHERE id = ?", (active["id"],)
            ).fetchone()
        else:
            connection.execute(
                "UPDATE referral_links SET active = 0 WHERE user_id = ? AND active = 1",
                (int(user_id),),
            )
            code = uuid.uuid4().hex[:10]
            connection.execute(
                """
                INSERT INTO referral_links (code, user_id, reward_cents, active, created_at)
                VALUES (?, ?, ?, 1, ?)
                """,
                (code, int(user_id), reward_cents, _now()),
            )
            row = connection.execute(
                "SELECT * FROM referral_links WHERE code = ?", (code,)
            ).fetchone()
    _backup_hook("referral_link")
    return dict(row) if row else None


def get_referral_link_by_code(code: str, active_only: bool = True) -> dict | None:
    code = (code or "").strip()
    if not code:
        return None
    clause = " AND active = 1" if active_only else ""
    with connect() as connection:
        row = connection.execute(
            f"SELECT * FROM referral_links WHERE code = ?{clause}", (code,)
        ).fetchone()
    return dict(row) if row else None


def get_active_referral_link(user_id: int) -> dict | None:
    with connect() as connection:
        row = connection.execute(
            """
            SELECT * FROM referral_links
            WHERE user_id = ? AND active = 1 ORDER BY id DESC LIMIT 1
            """,
            (int(user_id),),
        ).fetchone()
    return dict(row) if row else None


def active_referral_links_map() -> dict[int, dict]:
    """كل الروابط النشطة مفهرسة بمعرّف المستخدم (استعلام واحد للوحة)."""
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT * FROM referral_links r
            WHERE r.active = 1
              AND r.id = (SELECT MAX(id) FROM referral_links WHERE user_id = r.user_id AND active = 1)
            """
        ).fetchall()
    return {int(row["user_id"]): dict(row) for row in rows}


def set_language(telegram_id: int, language: str) -> None:
    with connect() as connection:
        connection.execute("UPDATE users SET language = ? WHERE telegram_id = ?", (language, telegram_id))


def set_wallet(telegram_id: int, wallet_type: str, address: str) -> None:
    with connect() as connection:
        connection.execute(
            "UPDATE users SET wallet_type = ?, wallet_address = ? WHERE telegram_id = ?",
            (wallet_type, address[:300], telegram_id),
        )


def set_image_consent(telegram_id: int) -> None:
    """تسجيل موافقة المستخدم على استخدام صوره في تحسين نماذج الذكاء الاصطناعي."""
    with connect() as connection:
        connection.execute(
            "UPDATE users SET image_consent_at = ? WHERE telegram_id = ?",
            (_now(), telegram_id),
        )


# ---- أنواع الصور والنقاط -------------------------------------------------

DEFAULT_CATEGORIES = (
    # (key, ar, en, icon, theme_key, theme_title, points_min, points_max, daily_limit, gender)
    ("nature_view", "منظر طبيعي", "Nature view", "🌿", "nature", "طبيعة ومناظر", 1, 3, 0, "any"),
    ("mountain", "جبل", "Mountain", "⛰️", "nature", "طبيعة ومناظر", 3, 3, 0, "any"),
    ("beach", "شاطئ", "Beach", "🏖️", "nature", "طبيعة ومناظر", 2, 2, 0, "any"),
    ("forest", "غابة", "Forest", "🌲", "nature", "طبيعة ومناظر", 2, 2, 0, "any"),
    ("market", "سوق", "Market", "🛒", "markets", "أسواق وأشياء", 1, 2, 0, "any"),
    ("shop", "متجر", "Shop", "🏪", "markets", "أسواق وأشياء", 2, 2, 0, "any"),
    ("restaurant", "مطعم", "Restaurant", "🍽️", "markets", "أسواق وأشياء", 2, 2, 0, "any"),
    ("car", "سيارة", "Car", "🚗", "markets", "أسواق وأشياء", 1, 1, 0, "any"),
    ("traffic_sign", "إشارة مرور", "Traffic sign", "🚦", "markets", "أسواق وأشياء", 2, 2, 0, "any"),
    ("women", "نساء", "Women", "👩", "people", "أشخاص", 2, 2, 0, "female"),
    ("man", "رجل", "Man", "👨", "people", "أشخاص", 1, 1, 0, "male"),
    ("faces", "وجوه", "Faces", "🧑", "people", "أشخاص", 1, 1, 0, "any"),
    ("adult_lingerie", "جريئة بملابس داخلية", "Explicit (lingerie)", "👙", "adult", "صور جريئة", 3, 3, 0, "female"),
    ("adult_bikini", "جريئة ببيكيني", "Explicit (bikini)", "🩱", "adult", "صور جريئة", 4, 4, 0, "female"),
    ("adult_nude", "جريئة بدون ملابس", "Explicit (nude)", "🫥", "adult", "صور جريئة", 5, 5, 0, "female"),
    ("adult_noface", "جريئة بدون وجه", "Explicit (no face)", "🎭", "adult", "صور جريئة", 5, 5, 0, "female"),
    ("adult_rear", "جريئة للمؤخرة", "Explicit (rear view)", "🍑", "adult", "صور جريئة", 5, 5, 0, "female"),
    ("adult_half", "نصف عاري", "Semi nude", "🩲", "adult", "صور جريئة", 6, 6, 0, "female"),
    ("adult_chest", "صدر عاري", "Bare chest", "🍒", "adult", "صور جريئة", 8, 8, 0, "female"),
    ("adult_full", "عاري تماماً", "Fully nude", "💦", "adult", "صور جريئة", 8, 8, 0, "female"),
)


def list_themes(active_only: bool = True, gender: str | None = None) -> list[dict]:
    """المستوى الأول: المجموعات مع عدد أنواعها ومجموع نقاطها.

    `gender` يقيّد المجموعات التي تحتوي أنواعاً خاصة بنوع الشخص.
    """
    categories = list_categories(active_only=active_only)
    themes: dict[str, dict] = {}
    for category in categories:
        if gender and category.get("gender") not in ("any", gender):
            continue
        key = category.get("theme_key") or category["group_name"] or "other"
        theme = themes.setdefault(
            key,
            {
                "key": key,
                "title": category.get("theme_title") or category["group_name"] or key,
                "icon": category["icon"],
                "count": 0,
                "points_min": category["points_min"],
                "points_max": category["points_max"],
            },
        )
        theme["count"] += 1
        theme["points_min"] = min(theme["points_min"], category["points_min"])
        theme["points_max"] = max(theme["points_max"], category["points_max"])
    return list(themes.values())


def list_categories_by_theme(
    theme_key: str, active_only: bool = True, gender: str | None = None
) -> list[dict]:
    """المستوى الثاني: أنواع مجموعة معيّنة (مع تقييد بنوع الشخص)."""
    return [
        category
        for category in list_categories(active_only=active_only)
        if (category.get("theme_key") or category["group_name"]) == theme_key
        and (not gender or category.get("gender") in ("any", gender))
    ]


def set_gender(telegram_id: int, gender: str) -> None:
    """حفظ نوع الشخص (ذكر/أنثى) لاختيار الأقسام المناسبة."""
    if gender not in ("male", "female"):
        return
    with connect() as connection:
        connection.execute(
            "UPDATE users SET gender = ? WHERE telegram_id = ?", (gender, telegram_id)
        )


def get_gender(telegram_id: int) -> str | None:
    with connect() as connection:
        row = connection.execute(
            "SELECT gender FROM users WHERE telegram_id = ?", (telegram_id,)
        ).fetchone()
    return row["gender"] if row and row["gender"] else None


def seed_categories() -> None:
    """يضيف التصنيفات الافتراضية الناقصة فقط دون المساس بأي تعديل للمالك.

    الأنواع المضافة من اللوحة تبقى محفوظة، وتعديلات الاسم/النقاط/القسم/الأيقونة/الجنس
    للأنواع الافتراضية لا تُستبدل عند إعادة تشغيل الخدمة.
    """
    with connect() as connection:
        for index, row in enumerate(DEFAULT_CATEGORIES):
            key, ar, en, icon, theme_key, theme_title, pmin, pmax, limit, gender = row
            connection.execute(
                """
                INSERT OR IGNORE INTO photo_categories
                (key, label_ar, label_en, icon, group_name, theme_key, theme_title,
                 points_min, points_max, daily_limit, gender, sort_order)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (key, ar, en, icon, theme_title, theme_key, theme_title, pmin, pmax, limit, gender, index),
            )
        # ترحيل المهام من المفتاح القديم إلى الجديد (آمن ومتكرر).
        connection.execute(
            "UPDATE tasks SET category = 'nature_view' WHERE category = 'nature'"
        )


def list_categories(active_only: bool = True) -> list[dict]:
    with connect() as connection:
        if active_only:
            rows = connection.execute(
                "SELECT * FROM photo_categories WHERE active = 1 ORDER BY sort_order, key"
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM photo_categories ORDER BY sort_order, key"
            ).fetchall()
    return [dict(row) for row in rows]


def get_category(key: str) -> dict | None:
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM photo_categories WHERE key = ?", (key,)
        ).fetchone()
    return dict(row) if row else None


def upsert_category(
    key: str,
    label_ar: str,
    label_en: str = "",
    icon: str = "📸",
    group_name: str = "عام",
    points_min: int = 1,
    points_max: int = 1,
    daily_limit: int = 0,
    active: bool = True,
    theme_key: str = "",
    theme_title: str = "",
    gender: str = "any",
    sort_order: int | None = None,
) -> dict | None:
    key = (key or "").strip().lower().replace(" ", "_")[:40]
    if not key or not label_ar.strip():
        return None
    points_min = max(0, int(points_min))
    points_max = max(points_min, int(points_max))
    theme_key = (theme_key or group_name or "general").strip()[:40]
    theme_title = (theme_title or group_name or theme_key).strip()[:50]
    if gender not in ("any", "male", "female"):
        gender = "any"
    with connect() as connection:
        if sort_order is None:
            existing = connection.execute(
                "SELECT sort_order FROM photo_categories WHERE key = ?", (key,)
            ).fetchone()
            sort_value = int(existing["sort_order"]) if existing else 999
        else:
            sort_value = max(0, int(sort_order))
        connection.execute(
            """
            INSERT INTO photo_categories
            (key, label_ar, label_en, icon, group_name, theme_key, theme_title,
             points_min, points_max, daily_limit, active, gender, sort_order)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                label_ar = excluded.label_ar,
                label_en = excluded.label_en,
                icon = excluded.icon,
                group_name = excluded.group_name,
                theme_key = excluded.theme_key,
                theme_title = excluded.theme_title,
                points_min = excluded.points_min,
                points_max = excluded.points_max,
                daily_limit = excluded.daily_limit,
                active = excluded.active,
                gender = excluded.gender,
                sort_order = excluded.sort_order
            """,
            (
                key,
                label_ar.strip()[:100],
                (label_en or label_ar).strip()[:100],
                (icon or "📸")[:4],
                (group_name or theme_title or "عام").strip()[:50],
                theme_key,
                theme_title,
                points_min,
                points_max,
                max(0, int(daily_limit)),
                int(bool(active)),
                gender,
                sort_value,
            ),
        )
        # توحيد عنوان القسم الظاهر لكل الأنواع المرتبطة بالمفتاح نفسه.
        connection.execute(
            """
            UPDATE photo_categories
            SET theme_title = ?, group_name = ?
            WHERE theme_key = ? AND key != ?
            """,
            (theme_title, theme_title, theme_key, key),
        )
        row = connection.execute(
            "SELECT * FROM photo_categories WHERE key = ?", (key,)
        ).fetchone()
    return dict(row) if row else None


def category_task_count(key: str) -> int:
    """عدد المهام المرتبطة بهذا النوع (لمنع حذف نوع له تاريخ مهام)."""
    with connect() as connection:
        row = connection.execute(
            "SELECT COUNT(*) FROM tasks WHERE category = ?", (key,)
        ).fetchone()
    return int(row[0]) if row else 0


def delete_stock(stock_id: str) -> bool:
    with connect() as connection:
        cursor = connection.execute("DELETE FROM stock_images WHERE id = ?", (stock_id,))
    return bool(cursor.rowcount)


def set_category_active(key: str, active: bool) -> bool:
    with connect() as connection:
        cursor = connection.execute(
            "UPDATE photo_categories SET active = ? WHERE key = ?", (int(bool(active)), key)
        )
    return bool(cursor.rowcount)


def delete_category(key: str) -> bool:
    with connect() as connection:
        cursor = connection.execute("DELETE FROM photo_categories WHERE key = ?", (key,))
    return bool(cursor.rowcount)


def points_to_cents(points: int) -> int:
    """نقاط → سنتات: 45 نقطة = 1$."""
    from config import POINTS_PER_DOLLAR

    return round(int(points) * 100 / POINTS_PER_DOLLAR)


def daily_category_usage(user_id: int, category: str, day: str | None = None) -> int:
    """عدد صور المستخدم من نوع معيّن اليوم (المحسوبة = المستهلكة)."""
    day = day or datetime.now(timezone.utc).date().isoformat()
    with connect() as connection:
        row = connection.execute(
            """
            SELECT COUNT(*) FROM tasks
            WHERE user_id = ? AND category = ? AND created_at LIKE ?
              AND status != 'rejected'
            """,
            (user_id, category, f"{day}%"),
        ).fetchone()
    return int(row[0]) if row else 0


def category_sent_recently(user_id: int, category: str, hours: int = 24) -> bool:
    """هل أرسل المستخدم صورة من هذا النوع خلال الساعات الأخيرة؟"""
    if not category:
        return False
    since = (
        datetime.now(timezone.utc) - timedelta(hours=hours)
    ).isoformat(timespec="seconds")
    with connect() as connection:
        row = connection.execute(
            """
            SELECT COUNT(*) FROM tasks
            WHERE user_id = ? AND category = ? AND created_at >= ? AND status != 'rejected'
            """,
            (user_id, category, since),
        ).fetchone()
    return bool(row and row[0])


# ---- أكواد الدخول ---------------------------------------------------------

CODE_RE = re.compile(r"^[A-Z]{2,4}[0-9]{3,8}$")


def normalize_code(code: str) -> str:
    """توحيد صيغة الكود: `#SF5124` ← `sf5124` / `# sf 5124`."""
    text = (code or "").strip().lstrip("#").replace(" ", "").upper()
    return f"#{text}" if text else ""


def add_access_code(code: str, label: str = "", max_uses: int = 1) -> dict | None:
    """يضيف كود دخول مسموح به. max_uses=0 يعني بلا حد."""
    normalized = normalize_code(code)
    if not normalized:
        return None
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO access_codes (code, label, max_uses, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(code) DO UPDATE SET
                label = excluded.label,
                max_uses = excluded.max_uses,
                active = 1
            """,
            (normalized, label[:200], max(0, int(max_uses)), _now()),
        )
        row = connection.execute(
            "SELECT * FROM access_codes WHERE code = ?", (normalized,)
        ).fetchone()
    return dict(row) if row else None


def list_access_codes() -> list[dict]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM access_codes ORDER BY created_at DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def get_access_code(code: str) -> dict | None:
    normalized = normalize_code(code)
    if not normalized:
        return None
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM access_codes WHERE code = ?", (normalized,)
        ).fetchone()
    return dict(row) if row else None


def redeem_access_code(code: str, telegram_id: int) -> tuple[bool, str]:
    """يستخدم كود الدخول: (نجاح، سبب الرفض)."""
    normalized = normalize_code(code)
    if not normalized:
        return False, "empty"
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM access_codes WHERE code = ?", (normalized,)
        ).fetchone()
        if row is None:
            return False, "unknown"
        if not row["active"]:
            return False, "disabled"
        if row["max_uses"] and row["uses"] >= row["max_uses"]:
            return False, "exhausted"
        connection.execute(
            """
            UPDATE access_codes
            SET uses = uses + 1,
                telegram_id = COALESCE(telegram_id, ?),
                used_at = ?
            WHERE code = ?
            """,
            (telegram_id, _now(), normalized),
        )
    return True, ""


def is_authorized(telegram_id: int) -> bool:
    """هل للمستخدم كود دخول صالح مرتبط بحسابه؟"""
    with connect() as connection:
        row = connection.execute(
            """
            SELECT 1 FROM access_codes
            WHERE telegram_id = ? AND active = 1
              AND (max_uses = 0 OR uses <= max_uses)
            LIMIT 1
            """,
            (telegram_id,),
        ).fetchone()
    return row is not None


def set_access_code_active(code: str, active: bool) -> bool:
    normalized = normalize_code(code)
    with connect() as connection:
        cursor = connection.execute(
            "UPDATE access_codes SET active = ? WHERE code = ?",
            (int(bool(active)), normalized),
        )
    return bool(cursor.rowcount)


def delete_access_code(code: str) -> bool:
    normalized = normalize_code(code)
    with connect() as connection:
        cursor = connection.execute("DELETE FROM access_codes WHERE code = ?", (normalized,))
    return bool(cursor.rowcount)


def complete_onboarding(telegram_id: int) -> None:
    notices: list[tuple[int, str, int]] = []
    with connect() as connection:
        user = connection.execute(
            """
            SELECT consent_at, referred_by, referral_link_code, referral_reward_cents
            FROM users WHERE telegram_id = ?
            """,
            (telegram_id,),
        ).fetchone()
        if not user:
            return
        if user["consent_at"]:
            return
        connection.execute(
            "UPDATE users SET consent_at = ? WHERE telegram_id = ?", (_now(), telegram_id)
        )
        referred_by = user["referred_by"]
        if not referred_by:
            return
        connection.execute(
            "UPDATE users SET referral_count = referral_count + 1 WHERE telegram_id = ?",
            (referred_by,),
        )
        inviter = connection.execute(
            "SELECT referral_count, referral_rewards, language FROM users WHERE telegram_id = ?",
            (referred_by,),
        ).fetchone()
        if not inviter:
            return
        link_code = user["referral_link_code"]
        link_reward = user["referral_reward_cents"]
        if link_code and link_reward is not None:
            # إحالة عبر رابط من اللوحة: تُمنح المكافأة المحددة لكل إحالة مكتملة.
            reward_cents = max(0, int(link_reward))
            connection.execute(
                "UPDATE referral_links SET uses = uses + 1, last_used_at = ? WHERE code = ?",
                (_now(), link_code),
            )
            paid_count = int(inviter["referral_rewards"] or 0) + (1 if reward_cents > 0 else 0)
            connection.execute(
                """
                UPDATE users
                SET referral_rewards = ?, balance_cents = balance_cents + ?
                WHERE telegram_id = ?
                """,
                (paid_count, reward_cents, referred_by),
            )
            if reward_cents > 0:
                connection.execute(
                    "INSERT INTO balance_logs (user_id, amount_cents, reason, created_at) VALUES (?,?,?,?)",
                    (referred_by, reward_cents, f"مكافأة إحالة عبر الرابط {link_code}", _now()),
                )
                notices.append((int(referred_by), inviter["language"] or "ar", reward_cents))
        else:
            # روابط الإحالة القديمة (بالمعرّف الرقمي): مكافأة عند بلوغ العدد المطلوب.
            granted = int(inviter["referral_rewards"] or 0)
            while inviter["referral_count"] >= (granted + 1) * REFERRALS_PER_REWARD:
                granted += 1
                connection.execute(
                    """
                    UPDATE users
                    SET referral_rewards = ?, balance_cents = balance_cents + ?
                    WHERE telegram_id = ?
                    """,
                    (granted, REFERRAL_REWARD_CENTS, referred_by),
                )
                connection.execute(
                    "INSERT INTO balance_logs (user_id, amount_cents, reason, created_at) VALUES (?,?,?,?)",
                    (
                        referred_by,
                        REFERRAL_REWARD_CENTS,
                        f"مكافأة إحالة ({granted} — {REFERRALS_PER_REWARD} إحالات)",
                        _now(),
                    ),
                )
                notices.append((int(referred_by), inviter["language"] or "ar", REFERRAL_REWARD_CENTS))
                inviter = connection.execute(
                    "SELECT referral_count, referral_rewards, language FROM users WHERE telegram_id = ?",
                    (referred_by,),
                ).fetchone()
                if not inviter:
                    break
    for inviter_id, language, amount_cents in notices:
        try:
            from i18n import T, lang_of

            text = T[lang_of(language)]["referral_reward_notice"].format(
                amount=f"{amount_cents / 100:.2f}"
            )
            notification_id = create_notification(inviter_id, "referral", text)
            command_id = add_command(
                None,
                "bot",
                "notify",
                {"user_id": inviter_id, "text": text, "notification_id": notification_id},
            )
            link_notification_command(notification_id, command_id)
        except Exception:
            pass
    _backup_hook("complete_onboarding")


def add_balance(telegram_id: int, amount_cents: int) -> None:
    with connect() as connection:
        connection.execute(
            "UPDATE users SET balance_cents = balance_cents + ? WHERE telegram_id = ?",
            (amount_cents, telegram_id),
        )
    if amount_cents:
        _backup_hook("add_balance")


def list_users(limit: int = 100) -> list[dict]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM users ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(row) for row in rows]


# ---- المهام ----------------------------------------------------------------

def create_task(
    *,
    user_id: int,
    kind: str,
    file_path: str | None = None,
    file_id: str | None = None,
    stock_id: str | None = None,
    description: str | None = None,
    category: str | None = None,
    points: int = 0,
    quality_score: int = 0,
    quality_note: str = "",
    quality_hash: str = "",
) -> str:
    task_id = uuid.uuid4().hex
    reward = PHOTO_REWARD_CENTS if kind == "upload" else CAPTION_REWARD_CENTS
    if points > 0:
        reward = points_to_cents(points)
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO tasks
            (id, user_id, kind, file_path, file_id, stock_id, description, reward_cents,
             category, points, quality_score, quality_note, quality_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task_id,
                user_id,
                kind,
                file_path,
                file_id,
                stock_id,
                description,
                reward,
                category,
                max(0, int(points)),
                max(0, int(quality_score)),
                quality_note[:200],
                quality_hash[:32],
                _now(),
            ),
        )
    return task_id


def recent_quality_hashes(user_id: int, limit: int = 30) -> list[str]:
    """بصمات آخر صور المستخدم لكشف التكرار."""
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT quality_hash FROM tasks
            WHERE user_id = ? AND quality_hash IS NOT NULL AND quality_hash != ''
            ORDER BY created_at DESC LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
    return [row[0] for row in rows]


def get_task(task_id: str) -> dict | None:
    with connect() as connection:
        row = connection.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return dict(row) if row else None


def list_tasks(status: str | None = None, limit: int = 100) -> list[dict]:
    with connect() as connection:
        if status:
            rows = connection.execute(
                """
                SELECT t.*, u.username FROM tasks t
                LEFT JOIN users u ON u.telegram_id = t.user_id
                WHERE t.status = ? ORDER BY t.created_at DESC LIMIT ?
                """,
                (status, limit),
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT t.*, u.username FROM tasks t
                LEFT JOIN users u ON u.telegram_id = t.user_id
                ORDER BY t.created_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
    return [dict(row) for row in rows]


def list_user_tasks(user_id: int, limit: int = 200) -> list[dict]:
    """كل مهام مستخدم معيّن للعرض في ملفه الشخصي."""
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT * FROM tasks WHERE user_id = ?
            ORDER BY created_at DESC LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def daily_images_sent(user_id: int, day: str | None = None) -> int:
    """عدد الصور التي أرسلها المستخدم اليوم (تُحتسب للحافز اليومي)."""
    day = day or datetime.now(timezone.utc).date().isoformat()
    with connect() as connection:
        row = connection.execute(
            """
            SELECT COUNT(*) FROM tasks
            WHERE user_id = ? AND kind = 'upload' AND created_at LIKE ?
              AND status != 'rejected'
            """,
            (user_id, f"{day}%"),
        ).fetchone()
    return int(row[0]) if row else 0


def review_task(
    task_id: str,
    decision: str,
    note: str = "",
    points: int | None = None,
    penalty_cents: int = 0,
) -> dict | None:
    """مراجعة المهمة: القبول يمنح النقاط (اختيارياً نقاط يحدّدها المالك)، والرفض يسجّل السبب.

    `penalty_cents` يخصم من رصيد المستخدم (مثل الإرسال خارج القسم المخصص).
    """
    task = get_task(task_id)
    if not task:
        return None
    if task["status"] != "pending":
        return None
    awarded_points = task["points"] if points is None else max(0, int(points))
    reward = points_to_cents(awarded_points) if awarded_points else task["reward_cents"]
    reward_reason = (
        f"مكافأة مهمة {task_id} ({task.get('kind') or ''}"
        f"{' - ' + (task.get('category') or '') if task.get('category') else ''})"
    ).strip()

    with connect() as connection:
        connection.execute(
            """
            UPDATE tasks
            SET status = ?, reviewer_note = ?, reviewed_at = ?, points = ?, reward_cents = ?
            WHERE id = ?
            """,
            (decision, note[:500], _now(), awarded_points, reward, task_id),
        )
        if decision == "accepted" and reward > 0:
            already_paid = connection.execute(
                "SELECT 1 FROM balance_logs WHERE user_id = ? AND reason LIKE ? LIMIT 1",
                (task["user_id"], f"%مكافأة مهمة {task_id}%"),
            ).fetchone()
            if not already_paid:
                connection.execute(
                    "UPDATE users SET balance_cents = balance_cents + ? WHERE telegram_id = ?",
                    (reward, task["user_id"]),
                )
                connection.execute(
                    "INSERT INTO balance_logs (user_id, amount_cents, reason, created_at) VALUES (?,?,?,?)",
                    (task["user_id"], reward, reward_reason[:200], _now()),
                )
        if penalty_cents:
            connection.execute(
                "UPDATE users SET balance_cents = balance_cents - ? WHERE telegram_id = ?",
                (penalty_cents, task["user_id"]),
            )
            connection.execute(
                "INSERT INTO balance_logs (user_id, amount_cents, reason, created_at) VALUES (?,?,?,?)",
                (task["user_id"], -penalty_cents, note or "خصم يدوي من المالك", _now()),
            )
    _backup_hook("review_task")
    return get_task(task_id)


# ---- سجل الرصيد وتعديله --------------------------------------------------


def log_balance_change(user_id: int, amount_cents: int, reason: str = "") -> None:
    with connect() as connection:
        connection.execute(
            "INSERT INTO balance_logs (user_id, amount_cents, reason, created_at) VALUES (?,?,?,?)",
            (user_id, amount_cents, reason[:200], _now()),
        )


def balance_logs(user_id: int, limit: int = 50) -> list[dict]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM balance_logs WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def user_ledger(user_id: int, limit: int = 1000) -> list[dict]:
    """كشف حساب موحّد لمستخدم مبني على سجل الرصيد الفعلي + تسوية الإحالات."""
    user = get_user(user_id)
    if not user:
        return []
    events: list[dict] = []

    with connect() as connection:
        log_rows = connection.execute(
            "SELECT id, amount_cents, reason, created_at FROM balance_logs WHERE user_id = ? ORDER BY id ASC",
            (user_id,),
        ).fetchall()
        ref_row = connection.execute(
            "SELECT referral_rewards, referral_count, created_at FROM users WHERE telegram_id = ?",
            (user_id,),
        ).fetchone()
        # للمعلومة: حالة السحوبات (لعرض الطلبات حتى لو لم يكن لها أثر مالي منفصل)
        wd_rows = connection.execute(
            "SELECT id, amount_cents, status, created_at, wallet_type, wallet_address FROM withdrawals WHERE user_id = ?",
            (user_id,),
        ).fetchall()

    for row in log_rows:
        reason = row["reason"] or "تعديل رصيد"
        amount = int(row["amount_cents"] or 0)
        kind = "balance_log"
        if reason.startswith("مكافأة مهمة"):
            kind = "task_reward"
        elif reason.startswith("طلب سحب #") and "حجز" in reason:
            kind = "withdrawal_requested"
        elif reason.startswith("إرجاع رصيد بسبب رفض السحب"):
            kind = "withdrawal_rejected_refund"
        elif reason.startswith("تأكيد دفع السحب"):
            kind = "withdrawal_paid"
        elif reason.startswith("خصم"):
            kind = "penalty"
        events.append(
            {
                "kind": kind,
                "date": row["created_at"],
                "amount_cents": amount,
                "label": reason,
                "ref": str(row["id"]),
                "meta": {"source": "balance_log"},
            }
        )

    # تسوية إحالات (إن وُجدت) — قد لا يكون لها سجل في balance_logs في البيانات القديمة
    if ref_row:
        ref_rewards = int(ref_row["referral_rewards"] or 0)
        if ref_rewards > 0:
            has_ref_log = any("إحالة" in str(e.get("label", "")) for e in events)
            if not has_ref_log:
                events.append(
                    {
                        "kind": "referral_reward",
                        "date": ref_row["created_at"],
                        "amount_cents": ref_rewards,
                        "label": f"مكافآت إحالة ({int(ref_row['referral_count'] or 0)} إحالة)",
                        "ref": f"ref:{user_id}",
                        "meta": {"referral_count": int(ref_row["referral_count"] or 0), "source": "synthetic"},
                    }
                )

    # أضف طلبات السحب كأحداث معلوماتية إن لم يظهر لها أي سجل (توافق بيانات قديمة)
    logged_withdrawal_ids = {str(e["label"]).split("#")[-1].split()[0] for e in events if "سحب #" in str(e.get("label", ""))}
    for row in wd_rows:
        wid = str(row["id"])
        if wid in logged_withdrawal_ids:
            continue
        amount = int(row["amount_cents"] or 0)
        status = row["status"]
        if status == "requested":
            label, signed, kind = "طلب سحب (قديم/بدون سجل)", -amount, "withdrawal_requested"
        elif status == "paid":
            label, signed, kind = "سحب مدفوع (قديم/بدون سجل)", -amount, "withdrawal_paid"
        else:
            label, signed, kind = "سحب مرفوض (قديم/بدون سجل)", 0, "withdrawal_rejected"
        events.append(
            {
                "kind": kind,
                "date": row["created_at"],
                "amount_cents": signed,
                "label": label,
                "ref": wid,
                "meta": {"status": status, "wallet_type": row["wallet_type"], "source": "withdrawals_table"},
            }
        )

    events.sort(key=lambda item: (item.get("date") or "", str(item.get("ref") or "")))
    running = 0
    for item in events:
        running += int(item["amount_cents"])
        item["running_balance_cents"] = running
    events.reverse()
    return events[:limit]

def set_balance(user_id: int, amount_cents: int, reason: str = "") -> dict | None:
    """يعيّن الرصيد على قيمة معيّنة (فرقه يُسجَّل)."""
    user = get_user(user_id)
    if not user:
        return None
    amount_cents = int(amount_cents)
    difference = amount_cents - user["balance_cents"]
    with connect() as connection:
        connection.execute(
            "UPDATE users SET balance_cents = ? WHERE telegram_id = ?", (amount_cents, user_id)
        )
    if difference:
        log_balance_change(user_id, difference, reason or "تعيين الرصيد")
    _backup_hook("set_balance")
    return get_user(user_id)


def adjust_balance(user_id: int, delta_cents: int, reason: str = "") -> dict | None:
    """يزيد أو ينقص الرصيد ويسجّل السبب."""
    user = get_user(user_id)
    if not user:
        return None
    with connect() as connection:
        connection.execute(
            "UPDATE users SET balance_cents = balance_cents + ? WHERE telegram_id = ?",
            (int(delta_cents), user_id),
        )
    if delta_cents:
        log_balance_change(user_id, int(delta_cents), reason)
    _backup_hook("adjust_balance")
    return get_user(user_id)


def clear_balance(user_id: int, reason: str = "") -> dict | None:
    """يصفّر الرصيد بالكامل (تحويل الأموال أو مخالفة)."""
    user = get_user(user_id)
    if not user:
        return None
    amount = user["balance_cents"]
    with connect() as connection:
        connection.execute("UPDATE users SET balance_cents = 0 WHERE telegram_id = ?", (user_id,))
    if amount:
        log_balance_change(user_id, -amount, reason or "تصفير الرصيد")
    _backup_hook("clear_balance")
    return get_user(user_id)


# ---- خصم الـ35% بعد 24 ساعة ---------------------------------------------


def due_daily_penalties(hours: int = 24) -> list[dict]:
    """أيام مستحقة للخصم: صور قُبلت قبل 24 ساعة ويومها لم يُعالج بعد."""
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT t.user_id AS user_id,
                   substr(t.created_at, 1, 10) AS day,
                   COUNT(*) AS images,
                   COALESCE(SUM(t.points), 0) AS points
            FROM tasks t
            LEFT JOIN daily_penalties p
              ON p.user_id = t.user_id AND p.day = substr(t.created_at, 1, 10)
            WHERE t.kind = 'upload' AND t.status = 'accepted'
              AND t.created_at <= ? AND p.processed_at IS NULL
            GROUP BY t.user_id, day
            """,
            (cutoff,),
        ).fetchall()
    return [dict(row) for row in rows]


def apply_daily_penalty(user_id: int, day: str, images: int, points: int) -> int:
    """يخصم 35% إن قلّت صور اليوم عن الحد الأدنى. يعيد عدد النقاط المخصومة."""
    if images >= DAILY_MIN_IMAGES or points <= 0:
        with connect() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO daily_penalties (user_id, day, processed_at, deducted_points)
                VALUES (?, ?, ?, 0)
                """,
                (user_id, day, _now()),
            )
        return 0
    deducted = points * DAILY_PENALTY_PERCENT // 100
    with connect() as connection:
        connection.execute(
            "UPDATE users SET balance_cents = balance_cents - ? WHERE telegram_id = ?",
            (points_to_cents(deducted), user_id),
        )
        connection.execute(
            """
            INSERT OR REPLACE INTO daily_penalties (user_id, day, processed_at, deducted_points)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, day, _now(), deducted),
        )
        connection.execute(
            "INSERT INTO balance_logs (user_id, amount_cents, reason, created_at) VALUES (?,?,?,?)",
            (user_id, -points_to_cents(deducted), f"خصم {DAILY_PENALTY_PERCENT}% — صور اليوم {images}", _now()),
        )
    _backup_hook("daily_penalty")
    return deducted


def delete_task(task_id: str) -> bool:
    """حذف مهمة من قاعدة البيانات (من اللوحة فقط)."""
    with connect() as connection:
        cursor = connection.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    return bool(cursor.rowcount)


def reopen_task(task_id: str) -> None:
    with connect() as connection:
        connection.execute(
            """
            UPDATE tasks
            SET status = 'pending', reviewer_note = NULL, reviewed_at = NULL,
                points = 0, reward_cents = 0
            WHERE id = ?
            """,
            (task_id,),
        )


def user_task_summary(user_id: int) -> dict:
    with connect() as connection:
        accepted = connection.execute(
            "SELECT COUNT(*) FROM tasks WHERE user_id = ? AND status = 'accepted'", (user_id,)
        ).fetchone()[0]
        rejected = connection.execute(
            "SELECT COUNT(*) FROM tasks WHERE user_id = ? AND status = 'rejected'", (user_id,)
        ).fetchone()[0]
        pending = connection.execute(
            "SELECT COUNT(*) FROM tasks WHERE user_id = ? AND status = 'pending'", (user_id,)
        ).fetchone()[0]
    return {"accepted": accepted, "rejected": rejected, "pending": pending}


def user_points_total(user_id: int) -> int:
    """مجموع نقاط المهام المقبولة للمستخدم."""
    with connect() as connection:
        row = connection.execute(
            """
            SELECT COALESCE(SUM(points), 0) FROM tasks
            WHERE user_id = ? AND status = 'accepted'
            """,
            (user_id,),
        ).fetchone()
    return int(row[0]) if row else 0


# ---- مخزون الصور -----------------------------------------------------------

def add_stock(file_path: str, label: str = "") -> str:
    stock_id = uuid.uuid4().hex
    with connect() as connection:
        connection.execute(
            "INSERT INTO stock_images (id, file_path, label, created_at) VALUES (?, ?, ?, ?)",
            (stock_id, file_path, label[:200], _now()),
        )
    return stock_id


def list_stock(active_only: bool = True) -> list[dict]:
    with connect() as connection:
        if active_only:
            rows = connection.execute(
                "SELECT * FROM stock_images WHERE active = 1 ORDER BY created_at DESC"
            ).fetchall()
        else:
            rows = connection.execute("SELECT * FROM stock_images ORDER BY created_at DESC").fetchall()
    return [dict(row) for row in rows]


def get_stock(stock_id: str) -> dict | None:
    with connect() as connection:
        row = connection.execute("SELECT * FROM stock_images WHERE id = ?", (stock_id,)).fetchone()
    return dict(row) if row else None


# ---- السحوبات -------------------------------------------------------------

def create_withdrawal(user_id: int, amount_cents: int, wallet_type: str, wallet_address: str) -> int:
    if amount_cents <= 0:
        raise ValueError("المبلغ غير صالح")
    with connect() as connection:
        user = connection.execute(
            "SELECT balance_cents FROM users WHERE telegram_id = ?", (user_id,)
        ).fetchone()
        if not user or user["balance_cents"] < amount_cents:
            raise ValueError("الرصيد غير كافٍ")
        connection.execute(
            "UPDATE users SET balance_cents = balance_cents - ? WHERE telegram_id = ?",
            (amount_cents, user_id),
        )
        cursor = connection.execute(
            """
            INSERT INTO withdrawals (user_id, amount_cents, wallet_type, wallet_address, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, amount_cents, wallet_type, wallet_address[:300], _now()),
        )
        withdrawal_id = int(cursor.lastrowid)
        connection.execute(
            "INSERT INTO balance_logs (user_id, amount_cents, reason, created_at) VALUES (?,?,?,?)",
            (user_id, -amount_cents, f"طلب سحب #{withdrawal_id} (حجز مؤقت)", _now()),
        )
        _backup_hook("create_withdrawal")
        return withdrawal_id


def list_withdrawals(user_id: int | None = None, limit: int = 100) -> list[dict]:
    with connect() as connection:
        if user_id:
            rows = connection.execute(
                "SELECT * FROM withdrawals WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM withdrawals ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
    return [dict(row) for row in rows]


def withdrawal_totals_by_user() -> dict[int, dict]:
    """عدد طلبات السحب ومجموع مبالغها لكل مستخدم (لعرضه في اللوحة)."""
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT user_id, COUNT(*) AS requests, COALESCE(SUM(amount_cents), 0) AS total_cents
            FROM withdrawals GROUP BY user_id
            """
        ).fetchall()
    return {
        row["user_id"]: {"requests": row["requests"], "total_cents": row["total_cents"]}
        for row in rows
    }


def set_withdrawal_status(withdrawal_id: int, status: str) -> dict | None:
    """تغيير حالة طلب سحب وإعادة الخصم عند الرفض. يُنفّذ مرةً ما دام معلقاً."""
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM withdrawals WHERE id = ?", (withdrawal_id,)
        ).fetchone()
        if not row:
            return None
        if row["status"] != "requested":
            return dict(row)
        connection.execute("UPDATE withdrawals SET status = ? WHERE id = ?", (status, withdrawal_id))
        if status == "rejected":
            connection.execute(
                "UPDATE users SET balance_cents = balance_cents + ? WHERE telegram_id = ?",
                (row["amount_cents"], row["user_id"]),
            )
            connection.execute(
                "INSERT INTO balance_logs (user_id, amount_cents, reason, created_at) VALUES (?,?,?,?)",
                (row["user_id"], row["amount_cents"], f"إرجاع رصيد بسبب رفض السحب #{withdrawal_id}", _now()),
            )
        elif status == "paid":
            connection.execute(
                "INSERT INTO balance_logs (user_id, amount_cents, reason, created_at) VALUES (?,?,?,?)",
                (row["user_id"], 0, f"تأكيد دفع السحب #{withdrawal_id}", _now()),
            )
        updated = connection.execute(
            "SELECT * FROM withdrawals WHERE id = ?", (withdrawal_id,)
        ).fetchone()
    return dict(updated)

init()
