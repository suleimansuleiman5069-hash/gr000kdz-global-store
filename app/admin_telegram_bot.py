"""Dedicated, read-only Telegram control panel for GR000KdZ administrators.

Operational actions remain in the authenticated API workflows. This bot exposes
live queue and subsystem visibility without bypassing their authorization gates.
"""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import func, select

from app.core.config import settings
from app.core.database import get_session_factory
from app.core.models import (
    AgentApplication,
    DigitalDeliveryOutbox,
    Order,
    Referral,
    RewardRedemption,
    Supplier,
    SupplierOffer,
)

logger = logging.getLogger(__name__)
dp = Dispatcher()


def configured_admin_ids() -> frozenset[int]:
    """Parse the explicit Telegram numeric-ID allowlist; malformed entries fail closed."""
    raw = settings.admin_telegram_ids.strip()
    if not raw:
        return frozenset()
    values: set[int] = set()
    for item in raw.split(","):
        token = item.strip()
        if not token or not token.isdecimal():
            return frozenset()
        value = int(token)
        if value <= 0:
            return frozenset()
        values.add(value)
    return frozenset(values)


def is_authorized_admin(telegram_id: int | None) -> bool:
    return telegram_id is not None and telegram_id in configured_admin_ids()


def admin_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="Orders", callback_data="admin:orders"),
            InlineKeyboardButton(text="Payments", callback_data="admin:payments"),
        ],
        [
            InlineKeyboardButton(text="Suppliers", callback_data="admin:suppliers"),
            InlineKeyboardButton(text="Digital delivery", callback_data="admin:delivery"),
        ],
        [
            InlineKeyboardButton(text="Referrals & agents", callback_data="admin:loyalty"),
            InlineKeyboardButton(text="Refresh overview", callback_data="admin:overview"),
        ],
    ])


async def _count(session, model, *conditions) -> int:
    statement = select(func.count()).select_from(model)
    if conditions:
        statement = statement.where(*conditions)
    return int(await session.scalar(statement) or 0)


async def build_overview() -> str:
    factory = get_session_factory()
    async with factory() as session:
        orders_total = await _count(session, Order)
        orders_pending = await _count(session, Order, Order.payment_status.in_({"unpaid", "pending"}))
        orders_refund = await _count(session, Order, Order.status == "REFUND_PENDING")
        suppliers_active = await _count(session, Supplier, Supplier.active.is_(True))
        offers_verified = await _count(session, SupplierOffer, SupplierOffer.status == "verified")
        delivery_pending = await _count(session, DigitalDeliveryOutbox, DigitalDeliveryOutbox.status == "pending")
        delivery_failed = await _count(session, DigitalDeliveryOutbox, DigitalDeliveryOutbox.status == "failed")
        referrals_pending = await _count(session, Referral, Referral.status == "pending")
        agents_pending = await _count(session, AgentApplication, AgentApplication.status == "pending")
        redemptions_pending = await _count(session, RewardRedemption, RewardRedemption.status == "pending")

    return (
        "GR000KdZ · Admin Control Panel\n\n"
        f"Orders: {orders_total} total · {orders_pending} awaiting payment\n"
        f"Refund review queue: {orders_refund}\n"
        f"Suppliers: {suppliers_active} active · {offers_verified} verified offers\n"
        f"Digital delivery: {delivery_pending} pending · {delivery_failed} failed\n"
        f"Referrals awaiting review: {referrals_pending}\n"
        f"Agent applications awaiting review: {agents_pending}\n"
        f"Reward redemptions awaiting review: {redemptions_pending}\n\n"
        f"Payment engine: {'READY' if settings.payments_ready else 'DISABLED'}\n"
        f"Supplier dispatch: {'ENABLED' if settings.supplier_dispatch_enabled else 'DISABLED'}\n"
        f"Digital delivery: {'ENABLED' if settings.digital_delivery_enabled else 'DISABLED'}\n\n"
        "This panel is currently read-only. Review and execution remain subject to "
        "the authenticated API, evidence, idempotency, and service-level gates."
    )


async def _queue_view(section: str) -> str:
    factory = get_session_factory()
    async with factory() as session:
        if section == "orders":
            rows = (await session.scalars(
                select(Order).order_by(Order.created_at.desc(), Order.id.desc()).limit(10)
            )).all()
            lines = [
                f"#{str(row.id)[:8]} · {row.status} · {row.payment_status} · "
                f"{row.amount_minor / 100:.2f} {row.currency}"
                for row in rows
            ]
            return "Latest orders\n\n" + ("\n".join(lines) if lines else "No orders.")
        if section == "payments":
            pending = await _count(session, Order, Order.payment_status.in_({"unpaid", "pending"}))
            refunds = await _count(session, Order, Order.status == "REFUND_PENDING")
            return (
                "Payment operations\n\n"
                f"Unpaid / pending orders: {pending}\n"
                f"Refund reconciliation cases: {refunds}\n"
                f"Checkout readiness: {'READY' if settings.payments_ready else 'DISABLED'}\n"
                "No payment or refund is initiated from this panel."
            )
        if section == "suppliers":
            suppliers = (await session.scalars(
                select(Supplier).order_by(Supplier.name.asc()).limit(20)
            )).all()
            lines = [
                f"{item.supplier_code} · {item.name} · "
                f"{'active' if item.active else 'inactive'} · "
                f"terms {'documented' if item.settlement_terms_documented else 'missing'}"
                for item in suppliers
            ]
            return "Supplier registry\n\n" + ("\n".join(lines) if lines else "No suppliers registered.")
        if section == "delivery":
            counts = {
                status: await _count(session, DigitalDeliveryOutbox, DigitalDeliveryOutbox.status == status)
                for status in ("pending", "sending", "sent", "failed")
            }
            return (
                "Digital delivery queue\n\n"
                + "\n".join(f"{key.title()}: {value}" for key, value in counts.items())
                + f"\nDispatch gate: {'ENABLED' if settings.digital_delivery_enabled else 'DISABLED'}"
            )
        if section == "loyalty":
            referrals = await _count(session, Referral, Referral.status == "pending")
            agents = await _count(session, AgentApplication, AgentApplication.status == "pending")
            redemptions = await _count(session, RewardRedemption, RewardRedemption.status == "pending")
            return (
                "Referral & loyalty review\n\n"
                f"Pending referrals: {referrals}\n"
                f"Pending agent applications: {agents}\n"
                f"Pending reward redemptions: {redemptions}"
            )
    return "Unknown admin section."


@dp.message(Command("start"))
@dp.message(Command("admin"))
async def admin_start(message: Message) -> None:
    telegram_id = message.from_user.id if message.from_user else None
    if not is_authorized_admin(telegram_id):
        await message.answer("Access denied.")
        return
    await message.answer(await build_overview(), reply_markup=admin_keyboard())


@dp.callback_query(F.data.startswith("admin:"))
async def admin_section(callback: CallbackQuery) -> None:
    if not is_authorized_admin(callback.from_user.id):
        await callback.answer("Access denied.", show_alert=True)
        return
    section = (callback.data or "").split(":", maxsplit=1)[1]
    if section == "overview":
        body = await build_overview()
    elif section in {"orders", "payments", "suppliers", "delivery", "loyalty"}:
        body = await _queue_view(section)
    else:
        await callback.answer("Unknown section.", show_alert=True)
        return
    if callback.message is not None:
        await callback.message.edit_text(body, reply_markup=admin_keyboard())
    await callback.answer()


async def main() -> None:
    if not settings.admin_telegram_bot_token:
        raise RuntimeError("ADMIN_TELEGRAM_BOT_TOKEN is required to start the admin bot")
    if not configured_admin_ids():
        raise RuntimeError("ADMIN_TELEGRAM_IDS must contain at least one valid numeric Telegram ID")
    bot = Bot(token=settings.admin_telegram_bot_token)
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    logging.basicConfig(level=settings.log_level)
    asyncio.run(main())
