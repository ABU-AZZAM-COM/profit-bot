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

import db_persistence
import media_storage

# الاستعادة قبل استيراد dashboard/store حتى لا ينشئ store.init() ملفاً فارغاً
# يحجب استعادة أحدث نسخة مشفّرة من GitHub أو Telegram.
db_persistence.restore_if_needed()

from dashboard import app as dashboard_app  # noqa: E402

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"
# تعطيل مؤقت لعامل جلسة Pyrogram أثناء التحكم المباشر المحلي بالجلسة المحفوظة
# لتجنّب AUTH_KEY_DUPLICATED؛ يُعاد العامل بعد انتهاء الحاجة.
WORKER_SCRIPTS = {
    "bot_adapter": "bot_adapter.py",
}

# إعادة تشغيل العامل المنهار داخل نفس العملية، دون انتظار إعادة نشر Render.
WORKER_CHECK_INTERVAL = 5
WORKER_RESTART_MIN_DELAY = 2
WORKER_RESTART_MAX_DELAY = 30
WORKER_STABLE_SECONDS = 60

# تأخير تشغيل العمال بعد بدء النسخة الجديدة: يمنع تداخل نشر Render (النسخة القديمة
# والجديدة معاً) من استخدام جلسة Pyrogram نفسها في نفس اللحظة (AUTH_KEY_DUPLICATED)
# ويمنع تضارب polling لبوت تيليجرام أثناء النشر.
WORKER_START_DELAYS = {"bot_adapter": 20, "pyrogram_client": 60}

workers: dict[str, subprocess.Popen] = {}
_restart_delays: dict[str, int] = {name: WORKER_RESTART_MIN_DELAY for name in WORKER_SCRIPTS}
_started_at: dict[str, float] = {}
_worker_logs: dict[str, object] = {}
_disabled: dict[str, str] = {}
_shutdown = threading.Event()
_monitor_thread: threading.Thread | None = None

app = FastAPI(
    title="Profit Bot service",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


def worker_states(processes: dict[str, subprocess.Popen]) -> dict[str, str]:
    states = {
        name: "running" if process.poll() is None else "stopped"
        for name, process in processes.items()
    }
    for name, reason in _disabled.items():
        if states.get(name) != "running":
            states[name] = reason
    return states


def health_state(processes: dict[str, subprocess.Popen]) -> tuple[dict, int]:
    states = worker_states(processes)
    healthy = len(states) == len(WORKER_SCRIPTS) and all(
        state == "running" for state in states.values()
    )
    return {"status": "healthy" if healthy else "degraded", "workers": states}, (
        200 if healthy else 503
    )


@app.api_route("/ping", methods=["GET", "HEAD"])
def ping() -> JSONResponse:
    """نبضة خفيفة لإبقاء الخدمة مستيقظة؛ لا تفحص العمال حتى لا تفشل أثناء إعادة التشغيل."""
    return JSONResponse({"ok": True})


@app.get("/health")
def health() -> JSONResponse:
    payload, status_code = health_state(workers)
    return JSONResponse(payload, status_code=status_code)


# لوحة التحكم تُخدم من نفس الخدمة وتُحمى بمصادقة ADMIN_TOKEN داخل dashboard.py.
# تُسجَّل بعد /ping و/health حتى تبقى نقاط الفحص في المقدمة.
app.mount("/", dashboard_app)


def validate_environment() -> None:
    required = ("BOT_TOKEN", "API_ID", "API_HASH", "OWNER_IDS", "PYROGRAM_SESSION_STRING")
    missing = [name for name in required if not os.getenv(name, "").strip()]
    if missing:
        raise SystemExit(
            "Set the required Render environment variables: " + ", ".join(missing)
        )
    if not os.getenv("ADMIN_TOKEN", "").strip():
        print(
            "[render] WARNING: ADMIN_TOKEN is not set; dashboard will reject external requests.",
            flush=True,
        )
    if not os.getenv("API_ID", "").strip().isdigit():
        raise SystemExit("API_ID must contain a numeric Telegram API ID.")
    owner_ids = os.getenv("OWNER_IDS", "").split(",")
    if not any(item.strip().isdigit() for item in owner_ids):
        raise SystemExit("OWNER_IDS must contain at least one numeric Telegram user ID.")


def _log_path(name: str) -> Path:
    return LOG_DIR / f"worker_{name}.log"


def _worker_log_tail(name: str, limit: int = 12) -> list[str]:
    """آخر أسطر سجل العامل، مع حجب أي سطر يحوي قيمة حساسة قبل طباعته."""
    path = _log_path(name)
    if not path.exists():
        return []
    sensitive = ("token", "api_hash", "session_string", "authorization", "password")
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    tail = [
        line.strip()[:300]
        for line in lines[-limit:]
        if not any(word in line.lower() for word in sensitive)
    ]
    return tail


def start_worker(name: str, script: str) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_file = open(_log_path(name), "a", encoding="utf-8")
    try:
        workers[name] = subprocess.Popen(
            [sys.executable, "-u", str(BASE_DIR / script)],
            cwd=BASE_DIR,
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )
    except Exception:
        log_file.close()
        raise
    _worker_logs[name] = log_file
    _started_at[name] = time.monotonic()


def monitor_workers() -> None:
    """يراقب العمال ويعيد تشغيل أي واحد توقف، مع تأخير متصاعد حقيقي حتى 30 ثانية."""
    while not _shutdown.wait(WORKER_CHECK_INTERVAL):
        for name, script in WORKER_SCRIPTS.items():
            if name in _disabled:
                continue
            process = workers.get(name)
            if process is None:
                # لم يبدأ بعد حسب جدول WORKER_START_DELAYS.
                continue
            now = time.monotonic()
            if process.poll() is None:
                if now - _started_at.get(name, now) >= WORKER_STABLE_SECONDS:
                    _restart_delays[name] = WORKER_RESTART_MIN_DELAY
                continue
            tail = _worker_log_tail(name)
            if name == "pyrogram_client" and any("AUTH_KEY_DUPLICATED" in line for line in tail):
                _disabled[name] = "needs_new_session"
                print(
                    "[render] pyrogram_client disabled until a new Pyrogram session is configured (AUTH_KEY_DUPLICATED).",
                    flush=True,
                )
                continue
            delay = _restart_delays[name]
            print(
                f"[render] worker {name} stopped (exit={process.poll()}); restart in {delay}s",
                flush=True,
            )
            for line in tail:
                print(f"[render:{name}] {line}", flush=True)
            if _shutdown.wait(delay):
                return
            try:
                start_worker(name, script)
            except Exception as error:  # pragma: no cover - يعتمد على بيئة التشغيل
                print(f"[render] failed to restart {name}: {error}", flush=True)
            _restart_delays[name] = min(delay * 2, WORKER_RESTART_MAX_DELAY)


def start_workers_delayed() -> None:
    """يشغّل العمال بعد تأخير مناسب لكل عامل؛ الخدمة تستجيب لـ /ping فوراً."""
    began = time.monotonic()
    for name, script in WORKER_SCRIPTS.items():
        delay = WORKER_START_DELAYS.get(name, 0)
        remaining = delay - (time.monotonic() - began)
        if remaining > 0 and _shutdown.wait(remaining):
            return
        if name in workers and workers[name] is not None:
            continue
        try:
            start_worker(name, script)
            print(f"[render] worker {name} started after {delay}s", flush=True)
        except Exception as error:  # pragma: no cover - يعتمد على بيئة التشغيل
            print(f"[render] failed to start {name}: {error}", flush=True)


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

    for log_file in _worker_logs.values():
        try:
            log_file.close()
        except OSError:
            pass
    _worker_logs.clear()


def start_media_sync() -> None:
    """يرفع ملفات الوسائط المحلية إلى التخزين المشفّر الدائم بدءاً من دقيقتين ثم كل 6 ساعات."""
    def loop() -> None:
        if _shutdown.wait(120):
            return
        while not _shutdown.is_set():
            try:
                media_storage.sync_all()
            except Exception as error:  # pragma: no cover - تشخيصي
                print(f"[media-sync] failed: {str(error)[:120]}", flush=True)
            if _shutdown.wait(6 * 3600):
                return

    threading.Thread(target=loop, name="media-sync", daemon=True).start()


def main() -> None:
    global _monitor_thread
    validate_environment()
    db_persistence.start_backup_scheduler()
    start_media_sync()
    try:
        threading.Thread(
            target=start_workers_delayed, name="worker-starter", daemon=True
        ).start()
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
