"""اختبارات الحفظ الدائم والمصادقة الجديدة للوحة."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import dashboard
import db_persistence
import store


def test_snapshot_roundtrip_and_restore(tmp_path, monkeypatch):
    monkeypatch.setattr(db_persistence, "BACKUP_PASSPHRASE", "test-passphrase")
    source = tmp_path / "source.db"
    monkeypatch.setattr(db_persistence, "DB_PATH", source)
    db_persistence._write_restore(b"") if False else None
    # ننشئ قاعدة صغيرة عبر نفس أداة الاستعادة من ملف المشروع الحقيقي
    import sqlite3

    conn = sqlite3.connect(source)
    conn.executescript(
        """
        CREATE TABLE users (telegram_id INTEGER PRIMARY KEY, balance_cents INTEGER, created_at TEXT);
        CREATE TABLE tasks (id TEXT PRIMARY KEY, created_at TEXT);
        CREATE TABLE t3 (id INTEGER);
        CREATE TABLE t4 (id INTEGER);
        CREATE TABLE t5 (id INTEGER);
        INSERT INTO users VALUES (1, 500, '2026-01-01T00:00:00+00:00');
        """
    )
    conn.commit()
    conn.close()

    blob = db_persistence.make_snapshot()
    assert blob.startswith(b"PBOT1")
    dump = db_persistence.decrypt_snapshot(blob)
    assert db_persistence._valid_sql_dump(dump)

    target = tmp_path / "restored.db"
    monkeypatch.setattr(db_persistence, "DB_PATH", target)
    assert db_persistence._write_restore(dump)
    check = sqlite3.connect(target)
    row = check.execute("SELECT balance_cents FROM users WHERE telegram_id = 1").fetchone()
    check.close()
    assert row[0] == 500


def test_tampered_snapshot_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(db_persistence, "BACKUP_PASSPHRASE", "test-passphrase")
    source = tmp_path / "source.db"
    monkeypatch.setattr(db_persistence, "DB_PATH", source)
    import sqlite3

    conn = sqlite3.connect(source)
    conn.executescript(
        "CREATE TABLE a(x); CREATE TABLE b(x); CREATE TABLE c(x); CREATE TABLE d(x); CREATE TABLE e(x);"
    )
    conn.commit()
    conn.close()
    blob = bytearray(db_persistence.make_snapshot())
    blob[-1] ^= 0xFF
    with pytest.raises(Exception):
        db_persistence.decrypt_snapshot(bytes(blob))


def test_backup_status_endpoint():
    client = TestClient(dashboard.app)
    res = client.get("/api/backup")
    assert res.status_code == 200
    payload = res.json()
    assert "targets_configured" in payload
    assert "row_counts" in payload
    assert "users" in payload["row_counts"]


def test_login_post_sets_httponly_cookie(monkeypatch):
    monkeypatch.setattr(dashboard, "ADMIN_TOKEN", "secret-pass-123")
    client = TestClient(dashboard.app)
    bad = client.post("/login", json={"token": "wrong"})
    assert bad.status_code == 401
    ok = client.post("/login", json={"token": "secret-pass-123"})
    assert ok.status_code == 200
    assert ok.json()["ok"] is True
    # الكوكي HttpOnly تسمح بالوصول للوحة وبالنقاط المحمية
    assert client.get("/").status_code == 200
    assert client.get("/api/stats").status_code == 200
    assert client.get("/panel").status_code == 200
    # بدون كوكي → إعادة توجيه
    fresh = TestClient(dashboard.app)
    redirected = fresh.get("/", follow_redirects=False)
    assert redirected.status_code in (302, 303, 307)
    assert redirected.headers["location"].startswith("/login")
    assert fresh.get("/api/stats").status_code == 401


def test_panel_page_contains_mobile_assets():
    client = TestClient(dashboard.app)
    page = client.get("/").text
    assert "@media (max-width:760px)" in page
    assert "مركز القيادة" in page
    assert "runBackup()" in page
    assert "doLogout()" in page
    assert "/api/backup" in page
    assert "manifest.webmanifest" in page
