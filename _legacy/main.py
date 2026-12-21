"""نقطة تشغيل بوت تليجرام."""

import logging

from telegram.ext import ApplicationBuilder

from config import BOT_TOKEN
from handlers.basic import register

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)


def main() -> None:
    if not BOT_TOKEN:
        raise SystemExit("أضف BOT_TOKEN إلى ملف .env لتشغيل بوت BotFather.")

    application = ApplicationBuilder().token(BOT_TOKEN).build()
    register(application)
    logging.info("البوت يعمل الآن عبر Polling...")
    application.run_polling()


if __name__ == "__main__":
    main()
