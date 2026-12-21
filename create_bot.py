"""إنشاء بوت جديد عبر @BotFather بجلسة مستخدم MTProto (Pyrogram).

يُدخل الرقم/الرمز من ملف مؤقت محلي، ثم يستخرج التوكن ويكتبه في .env
ويحفظ جلسة Pyrogram للاستخدامات القادمة.
"""

import asyncio
import builtins
import json
import logging
import re
import time
from pathlib import Path

from config import API_HASH, API_ID

BASE_DIR = Path(__file__).resolve().parent
INPUT_FILE = Path(r"C:\Users\AZZAM\AppData\Local\Temp\opencode\pyrogram_login.json")
SESSION_STRING_FILE = BASE_DIR / "session_string.txt"
ENV_FILE = BASE_DIR / ".env"

BOT_NAME = "مساعد الربح"
BOT_USERNAMES = ["rabih5_profit_bot", "rabih5_helper_bot", "profit_rabih5_bot"]

_token_pattern = re.compile(r"\b(\d{6,12}:[A-Za-z0-9_-]{30,})\b")


def _file_input(prompt: str = "") -> str:
    """بديل لـ input() يقرأ القيمة من ملف مؤقت."""
    if prompt:
        print("PROMPT:", prompt, flush=True)
    while True:
        if INPUT_FILE.exists():
            try:
                data = json.loads(INPUT_FILE.read_text(encoding="utf-8"))
                value = str(data.get("value", "")).strip()
                INPUT_FILE.unlink(missing_ok=True)
                if value:
                    print("INPUT_ACCEPTED", flush=True)
                    return value
            except (OSError, ValueError):
                pass
        time.sleep(0.5)


async def _last_message_id(client) -> int:
    async for message in client.get_chat_history("botfather", limit=1):
        return message.id
    return 0


async def _last_botfather_message(client, after_id: int = 0) -> tuple[int, str]:
    async for message in client.get_chat_history("botfather", limit=5):
        if message.id > after_id:
            return message.id, message.text or ""
    return after_id, ""


async def _step(client, text: str, after_id: int) -> tuple[int, str]:
    await client.send_message("botfather", text)
    for _ in range(40):
        await asyncio.sleep(0.5)
        new_id, reply = await _last_botfather_message(client, after_id)
        if new_id > after_id and reply:
            return new_id, reply
    return after_id, ""


def _write_token(token: str) -> None:
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    updated = False
    for index, line in enumerate(lines):
        if line.startswith("BOT_TOKEN="):
            lines[index] = f"BOT_TOKEN={token}"
            updated = True
            break
    if not updated:
        lines.append(f"BOT_TOKEN={token}")
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


async def create() -> None:
    from pyrogram import Client

    INPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    async with Client(str(BASE_DIR / "profit_user"), int(API_ID), API_HASH) as client:
        session_string = await client.export_session_string()
        SESSION_STRING_FILE.write_text(session_string, encoding="utf-8")
        print("SESSION_SAVED", flush=True)

        last_id = await _last_message_id(client)
        last_id, reply = await _step(client, "/newbot", last_id)
        print("STEP1:", reply[:300], flush=True)

        last_id, reply = await _step(client, BOT_NAME, last_id)
        print("STEP2:", reply[:300], flush=True)

        token = ""
        for username in BOT_USERNAMES:
            last_id, reply = await _step(client, username, last_id)
            print("STEP3:", reply[:300], flush=True)
            match = _token_pattern.search(reply)
            if match:
                token = match.group(1)
                break
            if "sorry" in reply.lower() or "already taken" in reply.lower():
                continue

        if not token:
            print("TOKEN_NOT_FOUND", flush=True)
            return
        _write_token(token)
        print("TOKEN_WRITTEN", flush=True)


def main() -> None:
    if not API_ID or not API_HASH:
        raise SystemExit("API_ID / API_HASH غير موجودين في .env")
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    builtins.input = _file_input
    try:
        asyncio.get_event_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())
    asyncio.run(create())


if __name__ == "__main__":
    main()
