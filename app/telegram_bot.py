import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import Message
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.database import database_is_ready, engine

logger = logging.getLogger(__name__)
dp = Dispatcher()


@dp.message(CommandStart())
async def start(message: Message) -> None:
    try:
        await database_is_ready()
    except (SQLAlchemyError, OSError):
        await message.answer(
            "الخدمة متاحة، لكن الاتصال بقاعدة البيانات غير متاح حالياً. "
            "يرجى المحاولة لاحقاً."
        )
        logger.exception("Telegram /start database readiness check failed")
        return

    await message.answer(
        "مرحباً بك في GR000KdZ Global Store.\n"
        "حالة الاتصال بقاعدة البيانات: متصل.\n"
        "هذه نسخة Staging للاختبار؛ المدفوعات والشحن غير مفعّلين."
    )


async def main() -> None:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required to start the bot")

    # Fail startup rather than run a bot that cannot reach its required database.
    await database_is_ready()
    bot = Bot(token=settings.telegram_bot_token)
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=settings.log_level)
    asyncio.run(main())
