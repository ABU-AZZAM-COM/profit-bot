"""تشغيل اللوحة ومكيّفي تليجرام في عملية واحدة."""

import subprocess
import sys
from pathlib import Path

import uvicorn

from config import DASHBOARD_PORT

BASE_DIR = Path(__file__).resolve().parent


def main() -> None:
    children = [
        subprocess.Popen([sys.executable, str(BASE_DIR / "bot_adapter.py")], cwd=BASE_DIR),
        subprocess.Popen([sys.executable, str(BASE_DIR / "pyrogram_client.py")], cwd=BASE_DIR),
    ]
    try:
        from dashboard import app

        uvicorn.run(app, host="127.0.0.1", port=DASHBOARD_PORT)
    finally:
        for child in children:
            child.terminate()


if __name__ == "__main__":
    main()
