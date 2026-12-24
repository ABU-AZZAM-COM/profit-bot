"""اختبارات التخزين المشفّر الدائم للوسائط والاستعادة عند الطلب."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import dashboard
import media_storage
import store

client = TestClient(dashboard.app)


def test_media_encryption_roundtrip_and_tamper(tmp_path, monkeypatch):
    monkeypatch.setattr(media_storage, "BACKUP_PASSPHRASE", "media-test-pass")
    data = b"\x89PNG\r\n\x1a\n" + b"secret-image-content" * 20
    blob = media_storage.encrypt_bytes(data)
    assert blob.startswith(b"PMED1")
    assert b"secret-image-content" not in blob
    assert media_storage.decrypt_bytes(blob) == data
    tampered = bytearray(blob)
    tampered[-1] ^= 0xFF
    with pytest.raises(Exception):
        media_storage.decrypt_bytes(bytes(tampered))


def test_backup_and_lazy_restore_of_file(tmp_path, monkeypatch):
    monkeypatch.setattr(media_storage, "GITHUB_BACKUP_TOKEN", "dummy-token")
    monkeypatch.setattr(media_storage, "BACKUP_PASSPHRASE", "media-test-pass")
    monkeypatch.setattr(media_storage, "MEDIA_DIR", tmp_path)
    media_storage._uploaded.clear()
    remote: dict[str, bytes] = {}
    monkeypatch.setattr(
        media_storage,
        "_github_put_blob",
        lambda relative, blob: remote.setdefault(relative, blob),
    )
    monkeypatch.setattr(media_storage, "_github_fetch_blob", lambda relative: remote.get(relative))

    relative = "inbox/photo_test.jpg"
    local = tmp_path / relative
    local.parent.mkdir(parents=True)
    local.write_bytes(b"image-bytes")
    result = media_storage.backup_file(local)
    assert result["ok"] is True
    assert relative in remote
    assert b"image-bytes" not in remote[relative], "الملف المحفوظ يجب أن يكون مشفّراً"
    assert media_storage.configured() is True

    local.unlink()
    restored = media_storage.ensure_local(relative)
    assert restored is not None and restored.exists()
    assert restored.read_bytes() == b"image-bytes"


def test_sync_all_counts_files_and_ignores_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(media_storage, "GITHUB_BACKUP_TOKEN", "dummy-token")
    monkeypatch.setattr(media_storage, "BACKUP_PASSPHRASE", "media-test-pass")
    monkeypatch.setattr(media_storage, "MEDIA_DIR", tmp_path)
    media_storage._uploaded.clear()
    uploaded = []
    monkeypatch.setattr(
        media_storage, "_github_put_blob", lambda relative, blob: uploaded.append(relative)
    )
    (tmp_path / "stock").mkdir()
    (tmp_path / "stock" / "a.png").write_bytes(b"aaa")
    (tmp_path / "inbox").mkdir()
    (tmp_path / "inbox" / "b.jpg").write_bytes(b"bbb")
    result = media_storage.sync_all()
    assert result["ok"] is True
    assert result["uploaded"] == 2
    assert sorted(uploaded) == ["inbox/b.jpg", "stock/a.png"]
    # المزامنة الثانية لا ترفع الملفات نفسها مجدداً
    again = media_storage.sync_all()
    assert again["uploaded"] == 0 and again["skipped"] == 2


def test_media_endpoint_restores_missing_file_and_404s(monkeypatch):
    monkeypatch.setattr(
        media_storage,
        "restore_file",
        lambda rel: (store.MEDIA_DIR / rel).parent.mkdir(parents=True, exist_ok=True)
        or (store.MEDIA_DIR / rel).write_bytes(b"restored-data")
        or True,
    )
    response = client.get("/media/inbox/missing_test.jpg")
    assert response.status_code == 200
    assert response.content == b"restored-data"
    monkeypatch.setattr(media_storage, "restore_file", lambda rel: False)
    missing = client.get("/media/inbox/never_exists.jpg")
    assert missing.status_code == 404


def test_media_status_and_sync_endpoints(monkeypatch):
    monkeypatch.setattr(
        media_storage,
        "sync_all",
        lambda force=False: {"ok": True, "uploaded": 1, "failed": 0, "skipped": 2, "errors": []},
    )
    res = client.post("/api/media/sync", json={})
    assert res.status_code == 200
    payload = res.json()
    assert payload["uploaded"] == 1 and payload["ok"] is True
    status = client.get("/api/media/status").json()
    assert status["ok"] is True and "configured" in status
    backup = client.get("/api/backup").json()
    assert "media" in backup
    page = client.get("/").text
    assert "async function syncMedia(btn)" in page
    assert "مزامنة الصور الآن" in page
