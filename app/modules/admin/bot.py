"""Dedicated Telegram control interface for GR000KdZ administrators."""
from __future__ import annotations

import logging

from aiogram import Dispatcher
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from sqlalchemy import func, select

from app.core.database import get_session_factory
from app.core.models import Order, Product, Supplier, TelegramUser
from app.modules.admin.models import AdminApprovalRequest, AdminUser
from app.modules.admin.service import (
    authenticate_admin,
    active_admin_session,
    has_admin_permission,
    revoke_admin_sessions,
)

logger = logging.getLogger(__name__)
admin_dp = Dispatcher()


@admin_dp.message(CommandStart())
async def admin_start(message: Message) -> None:
    if message.from_user is None:
        return
    factory = get_session_factory()
    async with factory() as session:
        user = await session.scalar(
            select(AdminUser).where(AdminUser.telegram_user_id == message.from_user.id)
        )
    if user is None or user.status != "active":
        await message.answer("GR000KdZ Admin: access is invitation-only. This Telegram ID is not active.")
        return
    await message.answer("GR000KdZ Admin Control Center. Use /login to authenticate, then /dashboard.")


@admin_dp.message(Command("login"))
async def admin_login(message: Message) -> None:
    if message.from_user is None:
        return
    parts = (message.text or "").split(maxsplit=2)
    try:
        await message.delete()
    except Exception:
        logger.warning("Could not delete an administrator login message immediately.")
    if len(parts) != 3:
        await message.answer("Login format: /login PASSWORD TOTP_CODE. The command message is deleted after receipt.")
        return
    password, mfa_code = parts[1], parts[2]
    factory = get_session_factory()
    async with factory() as session:
        async with session.begin():
            user = await authenticate_admin(
                session,
                telegram_user_id=message.from_user.id,
                password=password,
                mfa_code=mfa_code,
            )
    if user is None:
        await message.answer("Authentication failed. Check your credentials or contact the Super Admin.")
        return
    await message.answer("Authentication successful. Your administrative session is active for up to 8 hours. Use /dashboard.")


@admin_dp.message(Command("logout"))
async def admin_logout(message: Message) -> None:
    if message.from_user is None:
        return
    factory = get_session_factory()
    async with factory() as session:
        async with session.begin():
            user = await session.scalar(
                select(AdminUser).where(AdminUser.telegram_user_id == message.from_user.id)
            )
            count = await revoke_admin_sessions(session, user.id) if user else 0
    await message.answer("Administrative sessions revoked." if count else "No active administrative session.")


@admin_dp.message(Command("dashboard"))
async def admin_dashboard(message: Message) -> None:
    if message.from_user is None:
        return
    factory = get_session_factory()
    async with factory() as session:
        user = await session.scalar(
            select(AdminUser).where(AdminUser.telegram_user_id == message.from_user.id)
        )
        if user is None or user.status != "active":
            await message.answer("Access denied.")
            return
        active = await active_admin_session(session, message.from_user.id)
        if active is None or not await has_admin_permission(session, user.id, "dashboard.read"):
            await message.answer("Authentication required. Use /login.")
            return
        users = await session.scalar(select(func.count()).select_from(TelegramUser)) or 0
        products = await session.scalar(select(func.count()).select_from(Product)) or 0
        suppliers = await session.scalar(select(func.count()).select_from(Supplier)) or 0
        orders = await session.scalar(select(func.count()).select_from(Order)) or 0
        pending = await session.scalar(
            select(func.count()).select_from(AdminApprovalRequest).where(AdminApprovalRequest.status == "pending")
        ) or 0
    await message.answer(
        "GR000KdZ · ADMIN OVERVIEW\n"
        f"Customers: {users}\nProducts: {products}\nSuppliers: {suppliers}\n"
        f"Orders: {orders}\nPending approvals: {pending}\n\n"
        "These are live database counts. Financial totals and provider readiness are intentionally not inferred here."
    )
