"""قاعدة بيانات محلية مشتركة: وارد، أوامر، مستخدمون، مهام، مخزون وسحوبات."""

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from config import (
    CAPTION_REWARD_CENTS,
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
) -> str:
    message_id = uuid.uuid4().hex
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO messages
            (id, source, chat_id, chat_title, sender, text, media_type,
             media_file_id, message_ref, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                message_id, source, str(chat_id), chat_title, sender, text,
                media_type, media_file_id, str(message_ref), _now(),
            ),
        )
    return message_id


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
            (message_id, source, action, json.dumps(payload or {}, ensure_ascii=False), _now()),
        )
        return int(cursor.lastrowid)


def pending_commands(source: str) -> list[dict]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM commands WHERE source = ? AND status = 'pending' ORDER BY id LIMIT 50",
            (source,),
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


def register_user(telegram_id: int, username: str | None = None, referred_by: int | None = None) -> None:
    with connect() as connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO users (telegram_id, username, referred_by, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (telegram_id, username, referred_by, _now()),
        )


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


def complete_onboarding(telegram_id: int) -> None:
    with connect() as connection:
        user = connection.execute(
            "SELECT consent_at, referred_by FROM users WHERE telegram_id = ?",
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
            "SELECT referral_count, referral_rewards FROM users WHERE telegram_id = ?",
            (referred_by,),
        ).fetchone()
        granted = inviter["referral_rewards"]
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
            inviter = connection.execute(
                "SELECT referral_count, referral_rewards FROM users WHERE telegram_id = ?",
                (referred_by,),
            ).fetchone()


def add_balance(telegram_id: int, amount_cents: int) -> None:
    with connect() as connection:
        connection.execute(
            "UPDATE users SET balance_cents = balance_cents + ? WHERE telegram_id = ?",
            (amount_cents, telegram_id),
        )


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
) -> str:
    task_id = uuid.uuid4().hex
    reward = PHOTO_REWARD_CENTS if kind == "upload" else CAPTION_REWARD_CENTS
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO tasks
            (id, user_id, kind, file_path, file_id, stock_id, description, reward_cents, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (task_id, user_id, kind, file_path, file_id, stock_id, description, reward, _now()),
        )
    return task_id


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


def review_task(task_id: str, decision: str, note: str = "") -> dict | None:
    task = get_task(task_id)
    if not task:
        return None
    if task["status"] != "pending":
        return None
    with connect() as connection:
        connection.execute(
            """
            UPDATE tasks SET status = ?, reviewer_note = ?, reviewed_at = ? WHERE id = ?
            """,
            (decision, note[:500], _now(), task_id),
        )
        if decision == "accepted":
            connection.execute(
                "UPDATE users SET balance_cents = balance_cents + ? WHERE telegram_id = ?",
                (task["reward_cents"], task["user_id"]),
            )
    return get_task(task_id)


def reopen_task(task_id: str) -> None:
    with connect() as connection:
        connection.execute(
            """
            UPDATE tasks SET status = 'pending', reviewer_note = NULL, reviewed_at = NULL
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
        return int(cursor.lastrowid)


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
    """يغيّر حالة طلب السحب ويعيد الصف بعد التحديث. الرصيد يعود فقط عند الرفض."""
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
        updated = connection.execute(
            "SELECT * FROM withdrawals WHERE id = ?", (withdrawal_id,)
        ).fetchone()
    return dict(updated)


init()
