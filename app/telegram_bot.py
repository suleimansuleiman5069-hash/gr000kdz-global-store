import asyncio
import logging
from uuid import UUID

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message
from sqlalchemy import func, select

from app.core.config import settings
from app.core.database import get_session_factory
from app.core.models import Product, TelegramUser
from app.modules.users.service import upsert_telegram_user
from app.telegram_ui import (
    PAGE_SIZE,
    account_profile_text,
    category_keyboard,
    category_page_title,
    clamp_page,
    language_for,
    main_menu_keyboard,
    product_detail_keyboard,
    product_detail_text,
    product_list_keyboard,
    tr,
)

dp = Dispatcher()


async def _published_categories() -> list[str]:
    factory = get_session_factory()
    async with factory() as session:
        result = await session.scalars(
            select(Product.product_type)
            .where(Product.status == "published")
            .distinct()
            .order_by(Product.product_type.asc())
        )
        return list(result.all())


async def _show_categories(target: Message | CallbackQuery, language: str) -> None:
    categories = await _published_categories()
    message = (
        target.message if isinstance(target, CallbackQuery) else target
    )
    if message is None:
        return
    await message.answer(
        tr(language, "categories"),
        reply_markup=category_keyboard(categories, language),
    )


@dp.message(CommandStart())
async def start(message: Message) -> None:
    telegram_user = message.from_user
    if telegram_user is None:
        return
    factory = get_session_factory()
    async with factory() as session:
        async with session.begin():
            await upsert_telegram_user(
                session,
                telegram_id=telegram_user.id,
                username=telegram_user.username,
            )
    language = language_for(telegram_user.language_code)
    await message.answer(
        tr(language, "welcome"),
        reply_markup=main_menu_keyboard(language),
    )


@dp.message(Command("catalog"))
async def catalog(message: Message) -> None:
    language = language_for(message.from_user.language_code if message.from_user else None)
    await _show_categories(message, language)


@dp.callback_query(F.data == "catalog:home")
async def catalog_home(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    if callback.message is not None:
        await callback.message.edit_text(
            tr(language, "categories"),
            reply_markup=category_keyboard(await _published_categories(), language),
        )
    await callback.answer()


@dp.callback_query(F.data.startswith("category:"))
async def category_page(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    try:
        _, category, raw_page = (callback.data or "").split(":", maxsplit=2)
        requested_page = int(raw_page)
        if requested_page < 0 or requested_page > 100_000 or (category != "all" and not category.isalnum()):
            raise ValueError("invalid category or page")
    except ValueError:
        await callback.answer("Invalid catalog navigation.", show_alert=True)
        return

    factory = get_session_factory()
    async with factory() as session:
        filters = [Product.status == "published"]
        if category != "all":
            filters.append(Product.product_type == category)
        total = await session.scalar(
            select(func.count()).select_from(Product).where(*filters)
        ) or 0
        page = clamp_page(requested_page, total)
        result = await session.scalars(
            select(Product)
            .where(*filters)
            .order_by(Product.title.asc())
            .offset(page * PAGE_SIZE)
            .limit(PAGE_SIZE)
        )
        products = result.all()

    if callback.message is not None:
        await callback.message.edit_text(
            tr(language, "empty") if not products else category_page_title(category, page, language),
            reply_markup=product_list_keyboard(products, language, category, page, total),
        )
    await callback.answer()


@dp.callback_query(F.data.startswith("product:"))
async def product_detail(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    try:
        _, raw_product_id, return_category, raw_page = (callback.data or "").split(":", maxsplit=3)
        product_id = UUID(raw_product_id)
        return_page = int(raw_page)
        if return_page < 0 or return_page > 100_000:
            raise ValueError("invalid return page")
        if return_category != "all" and not return_category.isalnum():
            raise ValueError("invalid return category")
    except (ValueError, IndexError):
        await callback.answer("Invalid product reference.", show_alert=True)
        return

    factory = get_session_factory()
    async with factory() as session:
        product = await session.scalar(
            select(Product).where(Product.id == product_id, Product.status == "published")
        )

    if product is None:
        await callback.answer(tr(language, "product_missing"), show_alert=True)
        return

    if callback.message is not None:
        await callback.message.edit_text(
            product_detail_text(product, language),
            reply_markup=product_detail_keyboard(language, return_category, return_page),
        )
    await callback.answer()


@dp.callback_query(F.data == "menu:account")
async def menu_account(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    factory = get_session_factory()
    async with factory() as session:
        profile = await session.scalar(
            select(TelegramUser).where(
                TelegramUser.telegram_id == callback.from_user.id
            )
        )

    if callback.message is not None:
        if profile is None:
            response_text = tr(language, "account_unavailable")
        else:
            response_text = account_profile_text(
                profile.telegram_id, profile.username, language
            )
        await callback.message.edit_text(
            response_text,
            reply_markup=main_menu_keyboard(language),
        )
    await callback.answer()


@dp.callback_query(F.data == "menu:status")
async def menu_status(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    if callback.message is not None:
        await callback.message.edit_text(
            tr(language, "status_text"),
            reply_markup=main_menu_keyboard(language),
        )
    await callback.answer()


@dp.callback_query(F.data == "menu:support")
async def menu_support(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    if callback.message is not None:
        await callback.message.edit_text(
            tr(language, "support_text"),
            reply_markup=main_menu_keyboard(language),
        )
    await callback.answer()


@dp.message(Command("status"))
async def status(message: Message) -> None:
    language = language_for(message.from_user.language_code if message.from_user else None)
    await message.answer(
        tr(language, "status_text"),
        reply_markup=main_menu_keyboard(language),
    )


@dp.message(Command("support"))
async def support(message: Message) -> None:
    language = language_for(message.from_user.language_code if message.from_user else None)
    await message.answer(
        tr(language, "support_text"),
        reply_markup=main_menu_keyboard(language),
    )


async def main() -> None:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required to start the bot")
    bot = Bot(token=settings.telegram_bot_token)
    await dp.start_polling(bot)


if __name__ == "__main__":
    logging.basicConfig(level=settings.log_level)
    asyncio.run(main())
