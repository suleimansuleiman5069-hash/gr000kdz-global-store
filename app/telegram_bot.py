"""GR000KdZ Global Store Telegram Bot — customer-facing interface."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardMarkup,
    KeyboardButton,
)

from app.core.config import settings

logger = logging.getLogger(__name__)

dp = Dispatcher()


class OrderFlow(StatesGroup):
    selecting_category = State()
    selecting_product = State()
    confirming_country = State()
    confirming_order = State()


def main_menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🛒 تصفح المنتجات"), KeyboardButton(text="📦 طلباتي")],
            [KeyboardButton(text="🌍 الدول المتاحة"), KeyboardButton(text="ℹ️ المساعدة")],
            [KeyboardButton(text="🔐 حسابي")],
        ],
        resize_keyboard=True,
        input_field_placeholder="اختر من القائمة أو اكتب أمراً",
    )


def inline_categories() -> InlineKeyboardMarkup:
    # Placeholder categories — will be loaded from DB/API in production
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="إلكترونيات", callback_data="cat:electronics")],
            [InlineKeyboardButton(text="أزياء وموضة", callback_data="cat:fashion")],
            [InlineKeyboardButton(text="منزل وحديقة", callback_data="cat:home")],
            [InlineKeyboardButton(text="⬅️ رجوع", callback_data="menu:main")],
        ]
    )


@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    user = message.from_user
    name = user.full_name if user else "ضيف"
    await message.answer(
        f"مرحباً {name} 👋\n\n"
        "أنت في **GR000KdZ Global Store** — متجر عالمي بتقنية Zero-Inventory.\n\n"
        "• لا مخزون محلي: الموردون يشحنون مباشرة بعد البيع\n"
        "• تسعير ذكي مع هامش ربح مضمون\n"
        "• تغطية دول متعددة\n\n"
        "اختر من القائمة للبدء.",
        reply_markup=main_menu_kb(),
        parse_mode="Markdown",
    )


@dp.message(Command("help"))
@dp.message(F.text == "ℹ️ المساعدة")
async def cmd_help(message: Message) -> None:
    await message.answer(
        "**مساعدة GR000KdZ**\n\n"
        "/start — القائمة الرئيسية\n"
        "/orders — عرض طلباتك\n"
        "/status — حالة النظام\n\n"
        "للدعم: تواصل مع الإدارة.\n\n"
        "⚠️ المرحلة الحالية: بنية تحتية + واجهة أساسية. "
        "المدفوعات والشحن الفعلي يحتاجان تفويضاً منفصلاً.",
        parse_mode="Markdown",
        reply_markup=main_menu_kb(),
    )


@dp.message(Command("status"))
async def cmd_status(message: Message) -> None:
    await message.answer(
        f"✅ البوت يعمل\n"
        f"البيئة: `{settings.app_env}`\n"
        f"الحد الأدنى لهامش الربح: {settings.minimum_profit_rate * 100:.0f}%",
        parse_mode="Markdown",
    )


@dp.message(F.text == "🛒 تصفح المنتجات")
async def browse_products(message: Message, state: FSMContext) -> None:
    await state.set_state(OrderFlow.selecting_category)
    await message.answer(
        "اختر الفئة:",
        reply_markup=inline_categories(),
    )


@dp.callback_query(F.data.startswith("cat:"))
async def on_category(callback: CallbackQuery, state: FSMContext) -> None:
    cat = callback.data.split(":", 1)[1] if callback.data else "unknown"
    await state.update_data(category=cat)
    await state.set_state(OrderFlow.selecting_product)
    # Demo products — replace with real catalog service
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"منتج تجريبي 1 ({cat})", callback_data=f"prod:{cat}:demo1")],
            [InlineKeyboardButton(text=f"منتج تجريبي 2 ({cat})", callback_data=f"prod:{cat}:demo2")],
            [InlineKeyboardButton(text="⬅️ رجوع للفئات", callback_data="menu:categories")],
        ]
    )
    await callback.message.edit_text(f"فئة: {cat}\nاختر منتجاً:", reply_markup=kb)
    await callback.answer()


@dp.callback_query(F.data.startswith("prod:"))
async def on_product(callback: CallbackQuery, state: FSMContext) -> None:
    parts = (callback.data or "").split(":")
    sku = parts[-1] if len(parts) >= 3 else "unknown"
    await state.update_data(product_sku=sku)
    await state.set_state(OrderFlow.confirming_country)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🇩🇿 الجزائر", callback_data="country:DZ")],
            [InlineKeyboardButton(text="🇸🇦 السعودية", callback_data="country:SA")],
            [InlineKeyboardButton(text="🇦🇪 الإمارات", callback_data="country:AE")],
            [InlineKeyboardButton(text="⬅️ رجوع", callback_data="menu:categories")],
        ]
    )
    await callback.message.edit_text(
        f"المنتج: `{sku}`\nاختر بلد الشحن:",
        reply_markup=kb,
        parse_mode="Markdown",
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("country:"))
async def on_country(callback: CallbackQuery, state: FSMContext) -> None:
    country = (callback.data or "").split(":", 1)[-1]
    data = await state.get_data()
    sku = data.get("product_sku", "—")
    await state.update_data(destination_country=country)
    await state.set_state(OrderFlow.confirming_order)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ تأكيد الطلب (تجريبي)", callback_data="order:confirm")],
            [InlineKeyboardButton(text="❌ إلغاء", callback_data="menu:main")],
        ]
    )
    await callback.message.edit_text(
        f"**ملخص الطلب (وضع تجريبي)**\n\n"
        f"• المنتج: `{sku}`\n"
        f"• البلد: `{country}`\n\n"
        f"⚠️ لا يتم إنشاء طلب حقيقي أو خصم أو شحن في هذه المرحلة.\n"
        f"عند تفعيل المدفوعات سيتم ربط NOWPayments / مزود الدفع هنا.",
        reply_markup=kb,
        parse_mode="Markdown",
    )
    await callback.answer()


@dp.callback_query(F.data == "order:confirm")
async def on_order_confirm(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    await callback.message.edit_text(
        "✅ تم تسجيل نية الطلب (وضع sandbox).\n\n"
        f"SKU: `{data.get('product_sku')}`\n"
        f"Country: `{data.get('destination_country')}`\n\n"
        "الخطوة التالية عند الإطلاق: إنشاء Order + Payment Intent + Supplier Match.",
        parse_mode="Markdown",
    )
    await callback.answer("تم التسجيل التجريبي")


@dp.callback_query(F.data.in_({"menu:main", "menu:categories"}))
async def on_menu_nav(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.data == "menu:categories":
        await state.set_state(OrderFlow.selecting_category)
        await callback.message.edit_text("اختر الفئة:", reply_markup=inline_categories())
    else:
        await state.clear()
        await callback.message.edit_text("تم الرجوع للقائمة الرئيسية.")
        if callback.message:
            await callback.message.answer("القائمة:", reply_markup=main_menu_kb())
    await callback.answer()


@dp.message(F.text == "📦 طلباتي")
@dp.message(Command("orders"))
async def my_orders(message: Message) -> None:
    await message.answer(
        "لا توجد طلبات مسجلة بعد.\n"
        "عند تفعيل نظام الطلبات ستظهر هنا حالة كل طلب + رقم التتبع.",
        reply_markup=main_menu_kb(),
    )


@dp.message(F.text == "🌍 الدول المتاحة")
async def available_countries(message: Message) -> None:
    await message.answer(
        "الدول المدعومة حالياً (تجريبي):\n"
        "• DZ — الجزائر\n"
        "• SA — السعودية\n"
        "• AE — الإمارات\n\n"
        "سيتم ربطها بجدول coverage + supplier matching.",
        reply_markup=main_menu_kb(),
    )


@dp.message(F.text == "🔐 حسابي")
async def my_account(message: Message) -> None:
    user = message.from_user
    if not user:
        await message.answer("تعذر تحديد المستخدم.")
        return
    await message.answer(
        f"**حسابك**\n\n"
        f"• Telegram ID: `{user.id}`\n"
        f"• الاسم: {user.full_name}\n"
        f"• Username: @{user.username or '—'}",
        parse_mode="Markdown",
        reply_markup=main_menu_kb(),
    )


@dp.message()
async def fallback(message: Message) -> None:
    await message.answer(
        "لم أفهم الطلب. استخدم الأزرار أو /help.",
        reply_markup=main_menu_kb(),
    )


async def main() -> None:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required to start the bot")
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    bot = Bot(token=settings.telegram_bot_token)
    logger.info("Starting GR000KdZ Telegram bot (env=%s)", settings.app_env)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
