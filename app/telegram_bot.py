import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from sqlalchemy import select

from app.core.config import settings
from app.core.database import get_session_factory
from app.core.models import Product

dp = Dispatcher()
logger = logging.getLogger(__name__)


async def build_catalog_note() -> str:
    try:
        factory = get_session_factory()
        async with factory() as session:
            result = await session.scalars(
                select(Product)
                .where(Product.status == "published")
                .order_by(Product.title.asc())
            )
            products = result.all()
    except Exception:
        logger.exception("Telegram catalog database read failed")
        return "The catalog is temporarily unavailable. Please try again later."

    lines = ["GR000KdZ Global Marketplace"]
    if not products:
        lines.append("No products are currently available.")
    for product in products:
        price = product.base_price_minor / 100
        lines.append(f"• {product.title} — {price:.2f} {product.currency}")
    lines.extend(
        [
            "",
            "Checkout and payment collection are currently disabled.",
            "Official channel: https://t.me/GR000KdZ_GLOBAL_STORE",
            "Support: @GR000KDZ_SUPPORT",
        ]
    )
    return "\n".join(lines)


@dp.message(CommandStart())
async def start(message: Message) -> None:
    await message.answer(
        "Welcome to GR000KdZ Global Marketplace.\n\n"
        "Commands:\n"
        "/catalog — browse published products\n"
        "/status — service availability\n"
        "/support — contact support\n\n"
        "Payments are currently disabled."
    )


@dp.message(Command("catalog"))
async def catalog(message: Message) -> None:
    await message.answer(await build_catalog_note())


@dp.message(Command("status"))
async def status(message: Message) -> None:
    await message.answer(
        "Marketplace API: availability must be checked through the live health endpoint.\n"
        "Payments: disabled.\n"
        "Supplier fulfillment: not enabled.\n"
        "Support: @GR000KDZ_SUPPORT"
    )


@dp.message(Command("support"))
async def support(message: Message) -> None:
    await message.answer(
        "Support: @GR000KDZ_SUPPORT\n"
        "Official channel: https://t.me/GR000KdZ_GLOBAL_STORE"
    )


async def main() -> None:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required to start the bot")
    bot = Bot(token=settings.telegram_bot_token)
    await dp.start_polling(bot)


if __name__ == "__main__":
    logging.basicConfig(level=settings.log_level)
    asyncio.run(main())
