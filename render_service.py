"""تشغيل عاملي البوت مع نقطة /ping للإبقاء ونقطة /health للفحص؛ لوحة الإدارة لا تُحمّل هنا."""

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse

BASE_DIR = Path(__file__).resolve().parent
WORKER_SCRIPTS = {
    "bot_adapter": "bot_adapter.py",
    "pyrogram_client": "pyrogram_client.py",
}

# إعادة تشغيل العامل المنهار داخل نفس العملية، دون انتظار إعادة نشر Render.
WORKER_CHECK_INTERVAL = 5
WORKER_RESTART_MIN_DELAY = 2
WORKER_RESTART_MAX_DELAY = 30

workers: dict[str, subprocess.Popen] = {}
_restart_delays: dict[str, int] = {name: WORKER_RESTART_MIN_DELAY for name in WORKER_SCRIPTS}
_shutdown = threading.Event()
_monitor_thread: threading.Thread | None = None

app = FastAPI(
    title="Profit Bot service",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


def worker_states(processes: dict[str, subprocess.Popen]) -> dict[str, str]:
    return {
        name: "running" if process.poll() is None else "stopped"
        for name, process in processes.items()
    }


def health_state(processes: dict[str, subprocess.Popen]) -> tuple[dict, int]:
    states = worker_states(processes)
    healthy = len(states) == len(WORKER_SCRIPTS) and all(
        state == "running" for state in states.values()
    )
    return {"status": "healthy" if healthy else "degraded", "workers": states}, (
        200 if healthy else 503
    )


@app.get("/ping")
def ping() -> JSONResponse:
    """نبضة خفيفة لإبقاء الخدمة مستيقظة؛ لا تفحص العمال حتى لا تفشل أثناء إعادة التشغيل."""
    return JSONResponse({"ok": True})


@app.get("/health")
def health() -> JSONResponse:
    payload, status_code = health_state(workers)
    return JSONResponse(payload, status_code=status_code)


def validate_environment() -> None:
    required = ("BOT_TOKEN", "API_ID", "API_HASH", "OWNER_IDS", "PYROGRAM_SESSION_STRING")
    missing = [name for name in required if not os.getenv(name, "").strip()]
    if missing:
        raise SystemExit(
            "Set the required Render environment variables: " + ", ".join(missing)
        )
    if not os.getenv("API_ID", "").strip().isdigit():
        raise SystemExit("API_ID must contain a numeric Telegram API ID.")
    owner_ids = os.getenv("OWNER_IDS", "").split(",")
    if not any(item.strip().isdigit() for item in owner_ids):
        raise SystemExit("OWNER_IDS must contain at least one numeric Telegram user ID.")


def start_worker(name: str, script: str) -> None:
    workers[name] = subprocess.Popen(
        [sys.executable, "-u", str(BASE_DIR / script)],
        cwd=BASE_DIR,
    )
    _restart_delays[name] = WORKER_RESTART_MIN_DELAY


def monitor_workers() -> None:
    """يراقب العمال ويعيد تشغيل أي واحد توقف، مع تأخير متصاعد حتى 30 ثانية."""
    while not _shutdown.wait(WORKER_CHECK_INTERVAL):
        for name, script in WORKER_SCRIPTS.items():
            process = workers.get(name)
            if process is not None and process.poll() is None:
                _restart_delays[name] = WORKER_RESTART_MIN_DELAY
                continue
            delay = _restart_delays[name]
            print(
                f"[render] worker {name} stopped (exit={process.poll() if process else 'none'}); "
                f"restart in {delay}s",
                flush=True,
            )
            if _shutdown.wait(delay):
                return
            try:
                start_worker(name, script)
            except Exception as error:  # pragma: no cover - يعتمد على بيئة التشغيل
                print(f"[render] failed to restart {name}: {error}", flush=True)
                _restart_delays[name] = min(delay * 2, WORKER_RESTART_MAX_DELAY)


def stop_workers(processes: dict[str, subprocess.Popen]) -> None:
    for process in processes.values():
        if process.poll() is None:
            process.terminate()

    for process in processes.values():
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main() -> None:
    global _monitor_thread
    validate_environment()
    try:
        for name, script in WORKER_SCRIPTS.items():
            start_worker(name, script)
        _monitor_thread = threading.Thread(
            target=monitor_workers, name="worker-monitor", daemon=True
        )
        _monitor_thread.start()
        uvicorn.run(
            app,
            host="0.0.0.0",
            port=int(os.getenv("PORT", "10000")),
            log_level="info",
        )
    finally:
        _shutdown.set()
        if _monitor_thread is not None:
            _monitor_thread.join(timeout=5)
        stop_workers(workers)


if __name__ == "__main__":
    main()
