import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from app.core.config import settings

dp = Dispatcher()

CATALOG_NOTE = (
    "📦 كتالوج GR000KdZ Global Marketplace\n\n"
    "• EDU-BINANCE-101 — Binance Fundamentals (Course, published, 19 USD)\n"
    "• DIGITAL-CRYPTO-SECURITY-CHECKLIST — Crypto Security (Guide, published, 9 USD)\n"
    "• DIGITAL-LAUNCH-CHECKLIST-101 — Digital Product Launch Checklist (Guide, published, 9 USD)\n"
    "• DIGITAL-AI-AGENT-REVENUE-CHECKLIST — AI Agent Revenue Checklist (Guide, published, 12 USD)\n\n"
    "موردون: TOP_FLEXY, MUCHENG, YOUTOGAME, G2BULK\n\n"
    "المدفوعات غير مفعّلة حالياً حتى اعتماد مزود الدفع.\n"
    "للدعم: /support"
)


@dp.message(CommandStart())
async def start(message: Message) -> None:
    await message.answer(
        "مرحباً بك في GR000KdZ Global Marketplace.\n"
        "واجهة البيع الأساسية عبر تيليجرام.\n\n"
        "الأوامر:\n"
        "/catalog — عرض الكتالوج\n"
        "/status — حالة النظام\n"
        "/support — الدعم\n\n"
        "لا تُنفّذ مدفوعات حقيقية في هذه المرحلة."
    )


@dp.message(Command("catalog"))
async def catalog(message: Message) -> None:
    await message.answer(CATALOG_NOTE)


@dp.message(Command("status"))
async def status(message: Message) -> None:
    await message.answer(
        "النظام: بنية تحتية نشطة\n"
        "الحافة: https://gr000kdz-global-store.gr00okdz.workers.dev\n"
        "المدفوعات: معطّلة (501) حتى التفويض\n"
        "الشحن: معطّل\n"
        "قاعدة البيانات: مخطط أساسي مطبّق على Supabase"
    )


@dp.message(Command("support"))
async def support(message: Message) -> None:
    await message.answer(
        "قناة المتجر: @GR000KDZ_GLOBAL_STORE\n"
        "للحالات التشغيلية الحرجة استخدم البريد المسجّل للشركة."
    )


async def main() -> None:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required to start the bot")
    bot = Bot(token=settings.telegram_bot_token)
    await dp.start_polling(bot)


if __name__ == "__main__":
    logging.basicConfig(level=settings.log_level)
    asyncio.run(main())
