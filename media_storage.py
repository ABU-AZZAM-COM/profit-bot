"""تخزين دائم مشفّر لملفات الوسائط (الصور/الملفات) في فرع GitHub منفصل.

على Render Free يُفقد قرص الخدمة عند إعادة النشر/التشغيل، لذا تُشفَّر الملفات
بـ AES-GCM وتُرفع إلى فرع `media-store` في مستودع المشروع الخاص، ثم تُستعاد
تلقائياً عند أول طلب للملف بعد فقده من القرص المحلي.

لا تُطبع أي أسرار ولا تُخزَّن مفاتيح داخل الملفات؛ المفتاح مشتق من
BACKUP_PASSPHRASE (أو ADMIN_TOKEN) المحفوظ في بيئة الخدمة.
"""

import base64
import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from config import (
    BACKUP_PASSPHRASE,
    GITHUB_BACKUP_BRANCH,
    GITHUB_BACKUP_REPO,
    GITHUB_BACKUP_TOKEN,
    MEDIA_DIR,
    MEDIA_GITHUB_BRANCH,
)

MAGIC = b"PMED1"
PBKDF2_ROUNDS = 200_000
MAX_MEDIA_BYTES = 40 * 1024 * 1024
GITHUB_API = "https://api.github.com"

_lock = threading.Lock()
_branch_ready = False
_uploaded: set[str] = set()


def _derive_key(salt: bytes) -> bytes:
    if not BACKUP_PASSPHRASE:
        raise RuntimeError("BACKUP_PASSPHRASE / ADMIN_TOKEN غير مضبوط")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(), length=32, salt=salt, iterations=PBKDF2_ROUNDS
    )
    return kdf.derive(BACKUP_PASSPHRASE.encode("utf-8"))


def encrypt_bytes(data: bytes) -> bytes:
    salt = os.urandom(16)
    nonce = os.urandom(12)
    ciphertext = AESGCM(_derive_key(salt)).encrypt(nonce, data, MAGIC)
    return MAGIC + salt + nonce + ciphertext


def decrypt_bytes(blob: bytes) -> bytes:
    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 16 + 12 + 16:
        raise ValueError("صيغة ملف الوسائط المشفّر غير صالحة")
    pos = len(MAGIC)
    salt = blob[pos : pos + 16]
    nonce = blob[pos + 16 : pos + 28]
    ciphertext = blob[pos + 28 :]
    return AESGCM(_derive_key(salt)).decrypt(nonce, ciphertext, MAGIC)


def configured() -> bool:
    return bool(GITHUB_BACKUP_TOKEN and BACKUP_PASSPHRASE and GITHUB_BACKUP_REPO)


def relative_path(path_or_rel: str | Path) -> str:
    """يحوّل مساراً محلياً إلى مسار نسبي آمن داخل MEDIA_DIR."""
    candidate = Path(path_or_rel)
    base = Path(MEDIA_DIR)
    if candidate.is_absolute():
        try:
            rel = candidate.resolve().relative_to(base.resolve())
        except (ValueError, OSError):
            rel = Path(candidate.name)
    else:
        rel = candidate
    parts = [part for part in rel.parts if part not in ("", ".", "..")]
    if not parts:
        parts = [Path(candidate).name]
    return "/".join(parts)


def _github_headers() -> dict:
    return {
        "Authorization": "Bearer " + GITHUB_BACKUP_TOKEN,
        "Accept": "application/vnd.github+json",
        "User-Agent": "profit-bot-media",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _ensure_branch() -> None:
    global _branch_ready
    if _branch_ready:
        return
    with _lock:
        if _branch_ready:
            return
        url = (
            f"{GITHUB_API}/repos/{GITHUB_BACKUP_REPO}/branches/"
            f"{urllib.parse.quote(MEDIA_GITHUB_BRANCH)}"
        )
        req = urllib.request.Request(url, headers=_github_headers())
        try:
            with urllib.request.urlopen(req, timeout=20):
                _branch_ready = True
                return
        except urllib.error.HTTPError as error:
            if error.code != 404:
                raise
        main_req = urllib.request.Request(
            f"{GITHUB_API}/repos/{GITHUB_BACKUP_REPO}/branches/main",
            headers=_github_headers(),
        )
        with urllib.request.urlopen(main_req, timeout=20) as response:
            sha = json.loads(response.read().decode("utf-8"))["commit"]["sha"]
        create_req = urllib.request.Request(
            f"{GITHUB_API}/repos/{GITHUB_BACKUP_REPO}/git/refs",
            data=json.dumps(
                {"ref": f"refs/heads/{MEDIA_GITHUB_BRANCH}", "sha": sha}
            ).encode("utf-8"),
            method="POST",
            headers=_github_headers(),
        )
        try:
            with urllib.request.urlopen(create_req, timeout=20):
                pass
        except urllib.error.HTTPError as error:
            if error.code != 422:
                raise
        _branch_ready = True


def _remote_file_path(relative: str) -> str:
    return "media/" + relative.lstrip("/") + ".enc"


def _github_get_sha(relative: str) -> str | None:
    remote = _remote_file_path(relative)
    encoded = urllib.parse.quote(remote, safe="/")
    url = (
        f"{GITHUB_API}/repos/{GITHUB_BACKUP_REPO}/contents/{encoded}"
        f"?ref={urllib.parse.quote(MEDIA_GITHUB_BRANCH)}"
    )
    req = urllib.request.Request(url, headers=_github_headers())
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
            return data.get("sha")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def _github_put_blob(relative: str, blob: bytes) -> None:
    _ensure_branch()
    remote = _remote_file_path(relative)
    encoded = urllib.parse.quote(remote, safe="/")
    url = f"{GITHUB_API}/repos/{GITHUB_BACKUP_REPO}/contents/{encoded}"
    last_error: Exception | None = None
    for _attempt in range(2):
        try:
            sha = _github_get_sha(relative)
            body = {
                "message": f"chore(media): store encrypted media {relative} [skip render]",
                "content": base64.b64encode(blob).decode("ascii"),
                "branch": MEDIA_GITHUB_BRANCH,
            }
            if sha:
                body["sha"] = sha
            req = urllib.request.Request(
                url,
                data=json.dumps(body).encode("utf-8"),
                method="PUT",
                headers=_github_headers(),
            )
            with urllib.request.urlopen(req, timeout=60) as response:
                if response.status not in (200, 201):
                    raise RuntimeError(f"GitHub media HTTP {response.status}")
            return
        except Exception as error:  # نحاول مرة ثانية عند تضارب sha
            last_error = error
            _ensure_branch()
    raise RuntimeError(str(last_error)[:200])


def _github_fetch_blob(relative: str) -> bytes | None:
    if not configured():
        return None
    remote = _remote_file_path(relative)
    encoded = urllib.parse.quote(remote, safe="/")
    url = (
        f"{GITHUB_API}/repos/{GITHUB_BACKUP_REPO}/contents/{encoded}"
        f"?ref={urllib.parse.quote(MEDIA_GITHUB_BRANCH)}"
    )
    req = urllib.request.Request(url, headers=_github_headers())
    try:
        with urllib.request.urlopen(req, timeout=45) as response:
            data = json.loads(response.read().decode("utf-8"))
            return base64.b64decode(data.get("content") or "")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def backup_file(path_or_rel: str | Path, force: bool = False) -> dict:
    """يُشفّر ملفاً محلياً ويرفعه إلى فرع الوسائط في GitHub."""
    if not configured():
        return {"ok": False, "reason": "not_configured"}
    relative = relative_path(path_or_rel)
    if not force and relative in _uploaded:
        return {"ok": True, "skipped": True, "relative": relative}
    local = Path(MEDIA_DIR) / relative
    if not local.exists() and Path(path_or_rel).exists():
        local = Path(path_or_rel)
    if not local.exists() or not local.is_file():
        return {"ok": False, "reason": "missing", "relative": relative}
    size = local.stat().st_size
    if size > MAX_MEDIA_BYTES:
        return {"ok": False, "reason": "too_large", "relative": relative, "size": size}
    try:
        data = local.read_bytes()
        blob = encrypt_bytes(data)
        _github_put_blob(relative, blob)
        _uploaded.add(relative)
        return {"ok": True, "relative": relative, "bytes": len(data), "encrypted_bytes": len(blob)}
    except Exception as error:
        return {"ok": False, "reason": str(error)[:200], "relative": relative}


def restore_file(path_or_rel: str | Path) -> bool:
    """ينزّل النسخة المشفّرة من GitHub ويفك تشفيرها إلى القرص المحلي."""
    if not configured():
        return False
    relative = relative_path(path_or_rel)
    local = Path(MEDIA_DIR) / relative
    if local.exists():
        return True
    try:
        blob = _github_fetch_blob(relative)
        if not blob:
            return False
        data = decrypt_bytes(blob)
        local.parent.mkdir(parents=True, exist_ok=True)
        temp = local.with_name(local.name + ".tmp")
        temp.write_bytes(data)
        os.replace(temp, local)
        _uploaded.add(relative)
        return True
    except Exception:
        return False


def ensure_local(path_or_rel: str | Path) -> Path | None:
    """يعيد المسار المحلي للملف، ويستعيده من التخزين الآمن إذا كان مفقوداً."""
    relative = relative_path(path_or_rel)
    local = Path(MEDIA_DIR) / relative
    if local.exists():
        return local
    if restore_file(relative):
        return local
    return None


def sync_all(force: bool = False) -> dict:
    """يرفع كل ملفات الوسائط المحلية غير المرفوعة بعد (أو الكل عند force)."""
    if not configured():
        return {"ok": False, "reason": "not_configured", "uploaded": 0, "failed": 0, "skipped": 0}
    base = Path(MEDIA_DIR)
    uploaded = failed = skipped = 0
    errors: list[str] = []
    if not base.exists():
        return {"ok": True, "uploaded": 0, "failed": 0, "skipped": 0, "errors": []}
    for file_path in sorted(base.rglob("*")):
        if not file_path.is_file() or file_path.name.endswith(".tmp"):
            continue
        relative = relative_path(file_path)
        if not force and relative in _uploaded:
            skipped += 1
            continue
        result = backup_file(relative, force=force)
        if result.get("ok"):
            if result.get("skipped"):
                skipped += 1
            else:
                uploaded += 1
        else:
            failed += 1
            if len(errors) < 5:
                errors.append(f"{relative}: {result.get('reason')}")
    return {"ok": failed == 0, "uploaded": uploaded, "failed": failed, "skipped": skipped, "errors": errors}


def status() -> dict:
    return {
        "configured": configured(),
        "branch": MEDIA_GITHUB_BRANCH,
        "repo": GITHUB_BACKUP_REPO,
        "uploaded_this_session": len(_uploaded),
        "media_dir": str(MEDIA_DIR),
    }
