"""اختبارات نقطة صحة خدمة Render دون تشغيل عاملي Telegram."""

from unittest.mock import Mock

from fastapi.testclient import TestClient

import render_service


client = TestClient(render_service.app)


def _process(running: bool) -> Mock:
    process = Mock()
    process.poll.return_value = None if running else 1
    return process


def test_health_is_healthy_only_when_both_workers_are_running():
    payload, status_code = render_service.health_state(
        {
            "bot_adapter": _process(True),
            "pyrogram_client": _process(True),
        }
    )

    assert status_code == 200
    assert payload == {
        "status": "healthy",
        "workers": {"bot_adapter": "running", "pyrogram_client": "running"},
    }


def test_health_is_degraded_when_a_worker_stops():
    payload, status_code = render_service.health_state(
        {
            "bot_adapter": _process(True),
            "pyrogram_client": _process(False),
        }
    )

    assert status_code == 503
    assert payload["status"] == "degraded"
    assert payload["workers"]["pyrogram_client"] == "stopped"


def test_public_app_exposes_only_health_endpoint():
    render_service.workers = {
        "bot_adapter": _process(True),
        "pyrogram_client": _process(True),
    }
    response = client.get("/health")
    assert response.status_code == 200
    assert client.get("/docs").status_code == 404
    # اللوحة صارت مدمجة ومحمية بالمصادقة؛ المسار العام الجذر لم يعد 404.
    assert client.get("/login").status_code == 200


def test_ping_is_public_and_does_not_depend_on_workers():
    render_service.workers = {
        "bot_adapter": _process(False),
        "pyrogram_client": _process(False),
    }
    response = client.get("/ping")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_dashboard_api_requires_admin_token_when_configured(monkeypatch):
    import dashboard

    monkeypatch.setattr(dashboard, "ADMIN_TOKEN", "test-secret")
    assert client.get("/api/stats").status_code == 401
    ok = client.get("/api/stats", headers={"X-Admin-Token": "test-secret"})
    assert ok.status_code == 200
