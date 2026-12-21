"""تشغيل عاملي البوت مع نقطة صحة فقط؛ لوحة الإدارة لا تُحمّل هنا."""

import os
import subprocess
import sys
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse

BASE_DIR = Path(__file__).resolve().parent
WORKER_SCRIPTS = {
    "bot_adapter": "bot_adapter.py",
    "pyrogram_client": "pyrogram_client.py",
}
workers: dict[str, subprocess.Popen] = {}

app = FastAPI(
    title="Profit Bot health",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


def health_state(processes: dict[str, subprocess.Popen]) -> tuple[dict, int]:
    states = {
        name: "running" if process.poll() is None else "stopped"
        for name, process in processes.items()
    }
    healthy = len(states) == len(WORKER_SCRIPTS) and all(
        state == "running" for state in states.values()
    )
    return {"status": "healthy" if healthy else "degraded", "workers": states}, (
        200 if healthy else 503
    )


@app.get("/health")
def health():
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
    validate_environment()
    try:
        for name, script in WORKER_SCRIPTS.items():
            workers[name] = subprocess.Popen(
                [sys.executable, "-u", str(BASE_DIR / script)],
                cwd=BASE_DIR,
            )
        uvicorn.run(
            app,
            host="0.0.0.0",
            port=int(os.getenv("PORT", "10000")),
            log_level="info",
        )
    finally:
        stop_workers(workers)


if __name__ == "__main__":
    main()
