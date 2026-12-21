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
    assert client.get("/").status_code == 404
