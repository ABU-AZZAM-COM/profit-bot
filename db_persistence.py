"""حفظ بيانات المستخدمين باستمرار: لقطة مشفّرة في GitHub وTelegram + استعادة تلقائية.

على خطة Render Free نظام الملفات مؤقت، لذا قد يُفقد hub.db عند إعادة النشر أو
السكون. هذه الوحدة تأخذ لقطة متسقة من SQLite، تشفّرها بـ AES-GCM بمفتاح مشتق
من BACKUP_PASSPHRASE (أو ADMIN_TOKEN)، وتحفظها في فرع منفصل من المستودع
(db-backup) وفي محادثة Telegram، ثم تستعيد أحدث نسخة تلقائياً عند الإقلاع
إذا كان ملف قاعدة البيانات مفقوداً أو فارغاً.

لا تُخزَّن أي أسرار في هذا الملف ولا تُطبع في السجلات.
"""

import base64
import gzip
import io
import json
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

from config import (
    BACKUP_CHAT_ID,
    GITHUB_BACKUP_BRANCH,
    GITHUB_BACKUP_REPO,
    GITHUB_BACKUP_TOKEN,
    BACKUP_INTERVAL_SEC,
    BACKUP_MIN_INTERVAL_SEC,
    BACKUP_PASSPHRASE,
    BOT_TOKEN,
    DB_PATH,
)

MAGIC = b"PBOT1"
PBKDF2_ROUNDS = 200_000
TELEGRAM_API = "https://api.telegram.org"
GITHUB_API = "https://api.github.com"
BACKUP_FILENAME = "hub.db.enc"
BACKUP_TELEGRAM_NAME = "hub.db.enc"

_lock = threading.Lock()
_last_backup_at = 0.0
_last_status: dict = {"ok": False, "at": None, "targets": [], "error": None}
_change_timer: threading.Timer | None = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _derive_key(salt: bytes) -> bytes:
    if not BACKUP_PASSPHRASE:
        raise RuntimeError("BACKUP_PASSPHRASE / ADMIN_TOKEN غير مضبوط")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=PBKDF2_ROUNDS,
    )
    return kdf.derive(BACKUP_PASSPHRASE.encode("utf-8"))


def make_snapshot() -> bytes:
    """لقطة متسقة ومشفّرة من قاعدة SQLite الحالية."""
    if not DB_PATH.exists():
        raise RuntimeError("ملف قاعدة البيانات غير موجود")
    source = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=15)
    memory = sqlite3.connect(":memory:")
    try:
        source.backup(memory)
        raw = "".join(memory.iterdump()).encode("utf-8")
    finally:
        memory.close()
        source.close()
    compressed = gzip.compress(raw, compresslevel=6)
    salt = os.urandom(16)
    nonce = os.urandom(12)
    ciphertext = AESGCM(_derive_key(salt)).encrypt(nonce, compressed, MAGIC)
    return MAGIC + salt + nonce + ciphertext


def decrypt_snapshot(blob: bytes) -> bytes:
    """فك تشفير اللقطة والتحقق من سلامتها؛ يُعيد بايتات نص SQL لقاعدة البيانات."""
    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 16 + 12 + 16:
        raise ValueError("صيغة النسخة الاحتياطية غير صالحة")
    pos = len(MAGIC)
    salt, nonce, ciphertext = blob[pos : pos + 16], blob[pos + 16 : pos + 28], blob[pos + 28 :]
    compressed = AESGCM(_derive_key(salt)).decrypt(nonce, ciphertext, MAGIC)
    return gzip.decompress(compressed)


def _valid_sql_dump(sql_dump: bytes) -> bool:
    head = sql_dump[:4000].lower()
    return b"create table" in head and (b"begin transaction" in head or b"sqlite" in head)


def _write_restore(sql_dump: bytes) -> bool:
    if not _valid_sql_dump(sql_dump):
        raise ValueError("محتوى النسخة الاحتياطية لا يبدو قاعدة بيانات صالحة")
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = DB_PATH.with_suffix(".restore.tmp")
    conn = sqlite3.connect(tmp)
    try:
        conn.executescript(sql_dump.decode("utf-8"))
        conn.execute("PRAGMA journal_mode=WAL")
        conn.commit()
        count = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        if count < 5:
            raise ValueError("النسخة المستعادة لا تحتوي الجداول الأساسية")
    finally:
        conn.close()
    for suffix in ("-wal", "-shm"):
        stale = Path(str(DB_PATH) + suffix)
        if stale.exists():
            stale.unlink()
    os.replace(tmp, DB_PATH)
    return True


def _github_headers() -> dict:
    return {
        "Authorization": "Bearer " + GITHUB_BACKUP_TOKEN,
        "Accept": "application/vnd.github+json",
        "User-Agent": "profit-bot-backup",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _github_ensure_branch() -> None:
    """ينشئ فرع النسخ الاحتياطي من main إذا لم يكن موجوداً (مرة واحدة)."""
    url = f"{GITHUB_API}/repos/{GITHUB_BACKUP_REPO}/branches/{urllib.parse.quote(GITHUB_BACKUP_BRANCH)}"
    req = urllib.request.Request(url, headers=_github_headers())
    try:
        with urllib.request.urlopen(req, timeout=20):
            return
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    main_req = urllib.request.Request(
        f"{GITHUB_API}/repos/{GITHUB_BACKUP_REPO}/branches/main", headers=_github_headers()
    )
    with urllib.request.urlopen(main_req, timeout=20) as r:
        sha = json.loads(r.read().decode("utf-8"))["commit"]["sha"]
    ref_req = urllib.request.Request(
        f"{GITHUB_API}/repos/{GITHUB_BACKUP_REPO}/git/refs",
        data=json.dumps({"ref": f"refs/heads/{GITHUB_BACKUP_BRANCH}", "sha": sha}).encode("utf-8"),
        method="POST",
        headers=_github_headers(),
    )
    try:
        with urllib.request.urlopen(ref_req, timeout=20) as r:
            if r.status not in (200, 201):
                raise RuntimeError(f"branch create HTTP {r.status}")
    except urllib.error.HTTPError as e:
        # قد يُنشأ الفرع بالتزامن من عملية أخرى.
        if e.code != 422:
            raise


def _github_get_contents() -> str | None:
    path = "backups/" + BACKUP_FILENAME
    url = f"{GITHUB_API}/repos/{GITHUB_BACKUP_REPO}/contents/{path}?ref={urllib.parse.quote(GITHUB_BACKUP_BRANCH)}"
    req = urllib.request.Request(url, headers=_github_headers())
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
            return data.get("sha")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def _github_put(blob: bytes) -> None:
    _github_ensure_branch()
    path = "backups/" + BACKUP_FILENAME
    url = f"{GITHUB_API}/repos/{GITHUB_BACKUP_REPO}/contents/{path}"
    body = {
        "message": "chore(backup): encrypted database snapshot [skip render]",
        "content": base64.b64encode(blob).decode("ascii"),
        "branch": GITHUB_BACKUP_BRANCH,
    }
    sha = _github_get_contents()
    if sha:
        body["sha"] = sha
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), method="PUT", headers=_github_headers()
    )
    with urllib.request.urlopen(req, timeout=40) as r:
        if r.status not in (200, 201):
            raise RuntimeError(f"GitHub backup HTTP {r.status}")


def _github_fetch() -> bytes | None:
    path = "backups/" + BACKUP_FILENAME
    url = f"{GITHUB_API}/repos/{GITHUB_BACKUP_REPO}/contents/{path}?ref={urllib.parse.quote(GITHUB_BACKUP_BRANCH)}"
    req = urllib.request.Request(url, headers=_github_headers())
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
            return base64.b64decode(data["content"])
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def _telegram_post(method: str, payload: dict) -> dict:
    body = urllib.parse.urlencode(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{TELEGRAM_API}/bot{BOT_TOKEN}/{method}",
        data=body,
        method="POST",
        headers={"User-Agent": "profit-bot-backup"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def _telegram_send_document(blob: bytes) -> None:
    if not BACKUP_CHAT_ID or not BOT_TOKEN:
        return
    boundary = "----ProfitBotBackupBoundary"
    buf = io.BytesIO()
    fields = {"chat_id": str(BACKUP_CHAT_ID), "caption": f"🔐 نسخة احتياطية مشفّرة — {_now()}"}
    for key, value in fields.items():
        buf.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode("utf-8"))
    buf.write(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="document"; filename="{BACKUP_TELEGRAM_NAME}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode("utf-8")
    )
    buf.write(blob)
    buf.write(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    req = urllib.request.Request(
        f"{TELEGRAM_API}/bot{BOT_TOKEN}/sendDocument",
        data=buf.getvalue(),
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read().decode("utf-8"))
        if not data.get("ok"):
            raise RuntimeError("Telegram backup failed")


def _telegram_fetch() -> bytes | None:
    """يستعيد أحدث نسخة مشفّرة من آخر تحديثات البوت."""
    if not BOT_TOKEN:
        return None
    data = _telegram_post("getUpdates", {"offset": -30, "limit": 100, "timeout": 0})
    candidates = []
    for update in data.get("result") or []:
        msg = update.get("message") or update.get("channel_post") or {}
        doc = msg.get("document") or {}
        if doc.get("file_name") == BACKUP_TELEGRAM_NAME and doc.get("file_id"):
            candidates.append((msg.get("date") or 0, doc["file_id"]))
    if not candidates:
        return None
    _, file_id = max(candidates, key=lambda x: x[0])
    info = _telegram_post("getFile", {"file_id": file_id})
    result = info.get("result") or {}
    if not info.get("ok") or not result.get("file_path"):
        return None
    url = f"{TELEGRAM_API}/bot{BOT_TOKEN}/{result['file_path']}"
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


def run_backup(reason: str = "manual", force: bool = False) -> dict:
    """ينشئ نسخة مشفّرة ويحفظها في كل وجهة متاحة."""
    global _last_backup_at, _last_status
    with _lock:
        now = time.time()
        if not force and now - _last_backup_at < BACKUP_MIN_INTERVAL_SEC:
            return dict(_last_status, throttled=True)
        blob = make_snapshot()
        targets = []
        errors = []
        if GITHUB_BACKUP_TOKEN:
            try:
                _github_put(blob)
                targets.append("github")
            except Exception as exc:
                errors.append("github:" + str(exc)[:120])
        if BACKUP_CHAT_ID and BOT_TOKEN:
            try:
                _telegram_send_document(blob)
                targets.append("telegram")
            except Exception as exc:
                errors.append("telegram:" + str(exc)[:120])
        _last_backup_at = now
        _last_status = {
            "ok": bool(targets),
            "at": _now(),
            "reason": reason,
            "targets": targets,
            "error": "; ".join(errors) or None,
            "bytes": len(blob),
        }
        return dict(_last_status)


def _dump_score(sql_dump: bytes) -> tuple[int, str]:
    """تقييم محتوى النسخة: (مجموع الصفوف، أحدث طابع زمني) لاختيار الأحدث."""
    memory = sqlite3.connect(":memory:")
    try:
        memory.executescript(sql_dump.decode("utf-8"))
        rows = []
        stamps = []
        for (table,) in memory.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ):
            try:
                rows.append(memory.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
                cols = [c[1] for c in memory.execute(f'PRAGMA table_info("{table}")')]
                for col in ("created_at", "updated_at", "reviewed_at", "processed_at"):
                    if col in cols:
                        val = memory.execute(
                            f'SELECT MAX("{col}") FROM "{table}"'
                        ).fetchone()[0]
                        if val:
                            stamps.append(str(val))
            except sqlite3.Error:
                continue
        return sum(rows), max(stamps) if stamps else ""
    finally:
        memory.close()


def _local_score() -> tuple[int, str]:
    if not DB_PATH.exists():
        return 0, ""
    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        try:
            tables = [
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
            ]
            if len(tables) < 5:
                return 0, ""
            rows = []
            stamps = []
            for table in tables:
                rows.append(conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
                cols = [c[1] for c in conn.execute(f'PRAGMA table_info("{table}")')]
                for col in ("created_at", "updated_at", "reviewed_at", "processed_at"):
                    if col in cols:
                        val = conn.execute(f'SELECT MAX("{col}") FROM "{table}"').fetchone()[0]
                        if val:
                            stamps.append(str(val))
            return sum(rows), max(stamps) if stamps else ""
        finally:
            conn.close()
    except sqlite3.Error:
        return 0, ""


def restore_latest(force: bool = False) -> dict:
    """يجلب كل النسخ المتاحة ويستعيد الأحدث، أو يبقي المحلية إن كانت أحدث."""
    sources = []
    if GITHUB_BACKUP_TOKEN:
        sources.append(("github", _github_fetch))
    if BACKUP_CHAT_ID and BOT_TOKEN:
        sources.append(("telegram", _telegram_fetch))
    local_score = _local_score()
    best: tuple[tuple[int, str], str, bytes] | None = None
    errors = []
    for name, fetch in sources:
        try:
            blob = fetch()
            if not blob:
                continue
            dump = decrypt_snapshot(blob)
            if not _valid_sql_dump(dump):
                continue
            score = _dump_score(dump)
            if best is None or score > best[0]:
                best = (score, name, dump)
        except Exception as exc:
            errors.append(f"{name}: {str(exc)[:120]}")
    if best is None:
        return {"ok": False, "restored": False, "reason": "لا توجد نسخة صالحة", "errors": errors}
    score, name, dump = best
    if not force and score <= local_score:
        return {
            "ok": True,
            "restored": False,
            "reason": "قاعدة البيانات الحالية أحدث أو مساوية للنسخة المتاحة",
            "local_score": local_score,
            "backup_score": score,
        }
    _write_restore(dump)
    return {
        "ok": True,
        "restored": True,
        "source": name,
        "local_score_before": local_score,
        "backup_score": score,
        "errors": errors,
    }


def restore_if_needed() -> bool:
    """يستعيد أحدث نسخة إذا كانت قاعدة البيانات مفقودة/فارغة أو النسخة أحدث."""
    result = restore_latest(force=False)
    if result.get("restored"):
        print(f"[backup] restored hub.db from {result.get('source')}", flush=True)
        return True
    return False


def notify_change(reason: str = "change") -> None:
    """يجدول نسخة احتياطية مجمّعة بعد تعديل حساس دون إبطاء العملية الحالية."""
    global _change_timer
    if not (GITHUB_BACKUP_TOKEN or (BACKUP_CHAT_ID and BOT_TOKEN)):
        return
    with _lock:
        if _change_timer is not None:
            return
        _change_timer = threading.Timer(BACKUP_MIN_INTERVAL_SEC, _flush_change, args=(reason,))
        _change_timer.daemon = True
        _change_timer.start()


def _flush_change(reason: str) -> None:
    global _change_timer
    with _lock:
        _change_timer = None
    try:
        run_backup(reason, force=True)
    except Exception as exc:
        print(f"[backup] scheduled backup failed: {str(exc)[:160]}", flush=True)


def start_backup_scheduler() -> None:
    def loop() -> None:
        while True:
            time.sleep(BACKUP_INTERVAL_SEC)
            try:
                run_backup("periodic")
            except Exception as exc:
                print(f"[backup] periodic backup failed: {str(exc)[:160]}", flush=True)

    threading.Thread(target=loop, name="db-backup", daemon=True).start()


def status() -> dict:
    return {
        "db_path": DB_PATH.name,
        "db_bytes": DB_PATH.stat().st_size if DB_PATH.exists() else 0,
        "targets_configured": [n for n, ok in (
            ("github", bool(GITHUB_BACKUP_TOKEN)),
            ("telegram", bool(BACKUP_CHAT_ID and BOT_TOKEN)),
        ) if ok],
        "last_backup": dict(_last_status),
    }
