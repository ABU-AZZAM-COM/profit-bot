#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""جسر تنبيهات UptimeRobot ← Telegram لـ profit-bot (يعمل من GitHub Actions).

لا يحتاج جهاز Windows أو أي ملف أسرار محلي: يقرأ الأسرار من متغيرات البيئة
(UPTIMEROBOT_API_KEY، TELEGRAM_BOT_TOKEN، TELEGRAM_CHAT_ID) ويحفظ حالة
المراقبة في ملف الحالة المحدد بـ STATE_FILE.

المنطق مطابق لجسر مشروع المخالفات العسكرية:
- تنبيه عند التوقف المؤكد (status=9)؛
- تجاهل الفشل الأول (status=8) لتجنّب الإنذار الكاذب؛
- رسالة عودة مع مدة التوقف عند status=2؛
- تذكير كل 60 دقيقة أثناء استمرار التوقف.
"""

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

API_URL = "https://api.uptimerobot.com/v2/getMonitors"
MONITOR_ID = os.getenv("UPTIMEROBOT_MONITOR_ID", "805147519")
STATE_FILE = os.getenv("STATE_FILE", ".github/uptime-state.json")
UTC_OFFSET = 3
REMINDER_MINUTES = 60
DOWN_STATUSES = {8, 9}
STATUS_TEXT = {
    0: "متوقف مؤقتًا",
    1: "لم يُفحص بعد",
    2: "يعمل (Up)",
    8: "تعذّر الوصول",
    9: "متوقف (Down)",
}


def http_post(url: str, data: dict, timeout: int = 30) -> dict:
    body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, method="POST", headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def fmt_time(ts=None) -> str:
    tz = timezone(timedelta(hours=UTC_OFFSET))
    return datetime.fromtimestamp(ts or time.time(), tz=tz).strftime("%Y-%m-%d %H:%M") + f" (UTC+{UTC_OFFSET})"


def fmt_duration(seconds) -> str:
    minutes = max(0, int(seconds // 60))
    if minutes < 60:
        return f"{minutes} دقيقة"
    hours, rem = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} ساعة و{rem} دقيقة"
    days, hours = divmod(hours, 24)
    return f"{days} يوم و{hours} ساعة"


def send_telegram(token: str, chat_ids: list[str], text: str) -> None:
    for chat_id in chat_ids:
        if not chat_id:
            continue
        payload = http_post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": "true",
            },
            20,
        )
        if not payload.get("ok"):
            raise RuntimeError("telegram send failed: " + str(payload.get("description") or "")[:160])


def monitor_header(monitor: dict) -> str:
    name = monitor.get("friendly_name") or "profit-bot"
    url = monitor.get("url") or ""
    return f"<b>{name}</b>\n{url}"


def down_message(monitor: dict, status: int, down_since, reminding: bool = False) -> str:
    icon = "🟠" if status == 8 else "🔴"
    title = "تذكير: الخدمة ما زالت متوقفة" if reminding else "تنبيه: توقف الخدمة"
    lines = [
        f"{icon} <b>{title}</b>",
        "",
        monitor_header(monitor),
        f"<b>الحالة:</b> {STATUS_TEXT.get(status, status)}",
        f"<b>الوقت:</b> {fmt_time()}",
    ]
    if down_since:
        lines.append(f"<b>مدة التوقف:</b> {fmt_duration(time.time() - float(down_since))}")
    lines += ["", "<i>UptimeRobot ← profit-bot</i>"]
    return "\n".join(lines)


def up_message(monitor: dict, downtime) -> str:
    lines = [
        "🟢 <b>عادت الخدمة للعمل</b>",
        "",
        monitor_header(monitor),
        f"<b>الحالة:</b> {STATUS_TEXT[2]}",
    ]
    if downtime:
        lines.append(f"<b>مدة التوقف:</b> {fmt_duration(downtime)}")
    lines += [f"<b>الوقت:</b> {fmt_time()}", "", "<i>UptimeRobot ← profit-bot</i>"]
    return "\n".join(lines)


def load_state() -> dict:
    if not os.path.exists(STATE_FILE):
        return {"monitors": {}}
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data.get("monitors"), dict):
            return data
    except (json.JSONDecodeError, OSError):
        pass
    return {"monitors": {}}


def save_state(state: dict) -> None:
    parent = os.path.dirname(STATE_FILE)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        f.write(json.dumps(state, ensure_ascii=False, indent=2) + "\n")


def main() -> int:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_ids = [
        x.strip()
        for x in os.getenv("TELEGRAM_CHAT_ID", "").replace(" ", "").split(",")
        if x.strip().isdigit()
    ]
    ur_key = os.getenv("UPTIMEROBOT_API_KEY", "").strip()
    if not token or not chat_ids or not ur_key:
        print("MISSING_CONFIG")
        return 2

    if os.getenv("TEST_MODE") == "1":
        send_telegram(
            token,
            chat_ids,
            "✅ <b>اختبار جسر التنبيهات</b>\n\nربط UptimeRobot ← Telegram يعمل من GitHub Actions بنجاح.\n"
            + f"<b>الوقت:</b> {fmt_time()}",
        )
        print("TEST_SENT")
        return 0

    payload = http_post(
        API_URL,
        {"api_key": ur_key, "format": "json", "monitors": MONITOR_ID, "logs": 0, "response_times": 0},
    )
    if payload.get("stat") != "ok":
        print("UPTIMEROBOT_ERROR", str(payload.get("message") or "")[:120])
        return 1
    monitors = payload.get("monitors") or []
    if not monitors:
        print("MONITOR_NOT_FOUND")
        return 1
    monitor = monitors[0]
    status = int(monitor.get("status", 1))
    if status in (0, 1):
        print("STATUS_NOT_CHECKED", status)
        return 0

    state = load_state()
    entry = state["monitors"].get(MONITOR_ID) or {}
    prev_status = entry.get("status")
    down_since = entry.get("down_since")
    last_alert = entry.get("last_alert")
    alerted = bool(entry.get("alerted"))
    now = time.time()
    messages = []

    if status in DOWN_STATUSES:
        if prev_status is None:
            down_since = now
        elif prev_status not in DOWN_STATUSES:
            down_since = now
            if status == 9:
                alerted, last_alert = True, now
                messages.append(down_message(monitor, status, None))
            else:
                alerted = False
        elif not alerted:
            alerted, last_alert = True, now
            messages.append(down_message(monitor, status, down_since))
        elif last_alert and now - float(last_alert) >= REMINDER_MINUTES * 60:
            last_alert = now
            messages.append(down_message(monitor, status, down_since, reminding=True))
    elif status == 2:
        if prev_status in DOWN_STATUSES and alerted:
            downtime = now - float(down_since) if down_since else None
            messages.append(up_message(monitor, downtime))
        down_since, last_alert, alerted = None, None, False

    for text in messages:
        send_telegram(token, chat_ids, text)
        print("NOTIFIED", text.splitlines()[0])

    state["monitors"][MONITOR_ID] = {
        "name": monitor.get("friendly_name") or "profit-bot",
        "url": monitor.get("url") or "",
        "status": status,
        "down_since": down_since,
        "last_alert": last_alert,
        "alerted": alerted,
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    save_state(state)
    print("STATUS", status, "DOWN_SINCE", down_since, "ALERTED", alerted)
    return 0


if __name__ == "__main__":
    sys.exit(main())
