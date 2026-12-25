import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from app.core.config import settings
from app.modules.digital_factory.router import _DRAFTS

dp = Dispatcher()


def build_catalog_note() -> str:
    published = [
        d for d in _DRAFTS.values()
        if d.get("status") == "published" and d.get("quality_passed") and d.get("rights_cleared")
    ]
    lines = ["📦 كتالوج GR000KdZ Global Marketplace\n"]
    for d in published:
        price = d.get("base_price_minor", 0) // 100
        lines.append(f"• {d['sku']} — {d['title']} ({d['product_type']}, {price} USD)")
    lines.append("\nموردون: TOP_FLEXY, MUCHENG, YOUTOGAME, G2BULK")
    lines.append("\nالمدفوعات غير مفعّلة حالياً حتى اعتماد مزود الدفع.")
    lines.append("للدعم: /support")
    return "\n".join(lines)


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
    await message.answer(build_catalog_note())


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
