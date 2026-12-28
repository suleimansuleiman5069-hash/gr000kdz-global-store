"""Dedicated Telegram control interface for GR000KdZ administrators."""
from __future__ import annotations

import logging

from aiogram import Dispatcher
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from sqlalchemy import func, select

from app.core.database import get_session_factory
from app.core.models import Order, Product, Supplier, TelegramUser
from app.modules.admin.models import AdminApprovalRequest, AdminUser
from app.modules.admin.service import (
    accept_admin_invitation,
    activate_admin_after_mfa,
    authenticate_admin,
    active_admin_session,
    bootstrap_super_admin,
    clear_login_failures,
    create_admin_invitation,
    has_admin_permission,
    login_is_locked,
    record_failed_login,
    revoke_admin_sessions,
)

logger = logging.getLogger(__name__)
admin_dp = Dispatcher()


@admin_dp.message(CommandStart())
async def admin_start(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    factory = get_session_factory()
    async with factory() as session:
        user = await session.scalar(
            select(AdminUser).where(AdminUser.telegram_user_id == message.from_user.id)
        )
    if user is None:
        await message.answer(
            "GR000KdZ Admin Control Center. Access is invitation-only. "
            "Use the one-time bootstrap process only if you are the platform owner."
        )
    elif user.status == "invited":
        await message.answer("Your administrator identity is pending MFA activation. Use /verify-mfa CODE.")
    elif user.status != "active":
        await message.answer("This administrator account is suspended or revoked.")
    else:
        await message.answer("GR000KdZ Admin Control Center. Use /login, then /dashboard.")


@admin_dp.message(Command("bootstrap"))
async def admin_bootstrap(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    try:
        await message.delete()
    except TelegramAPIError:
        logger.warning("Could not delete an administrator bootstrap message immediately.")
    if len(parts) != 3:
        await message.answer("Bootstrap format: /bootstrap ONE_TIME_TOKEN PASSWORD")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            _user, mfa_secret = await bootstrap_super_admin(
                session,
                telegram_user_id=message.from_user.id,
                bootstrap_token=parts[1],
                password=parts[2],
            )
    except ValueError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        "Owner identity created in pending state. Add this TOTP secret to your authenticator app, "
        "then send /verify-mfa CODE. Delete this message after enrolling the authenticator; do not share this secret.\n\n"
        f"TOTP secret: <code>{mfa_secret}</code>",
        parse_mode="HTML",
    )


@admin_dp.message(Command("accept"))
async def admin_accept_invitation(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    try:
        await message.delete()
    except TelegramAPIError:
        logger.warning("Could not delete an administrator invitation message immediately.")
    if len(parts) != 3:
        await message.answer("Invitation format: /accept INVITATION_TOKEN PASSWORD")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            _user, mfa_secret = await accept_admin_invitation(
                session,
                telegram_user_id=message.from_user.id,
                invitation_token=parts[1],
                password=parts[2],
            )
    except ValueError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        "Invitation accepted. Add this TOTP secret to your authenticator app, "
        "then send /verify-mfa CODE. Do not share this secret.\n\n"
        f"TOTP secret: <code>{mfa_secret}</code>",
        parse_mode="HTML",
    )


@admin_dp.message(Command("verify-mfa"))
async def admin_verify_mfa(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    try:
        await message.delete()
    except TelegramAPIError:
        logger.warning("Could not delete an administrator MFA message immediately.")
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /verify-mfa SIX_DIGIT_CODE")
        return
    factory = get_session_factory()
    async with factory() as session, session.begin():
        if await login_is_locked(session, message.from_user.id):
            activated = False
            locked = True
        else:
            locked = False
            activated = await activate_admin_after_mfa(
                session, telegram_user_id=message.from_user.id, code=parts[1]
            )
            if activated:
                await clear_login_failures(session, message.from_user.id)
            else:
                await record_failed_login(session, message.from_user.id)
    if locked:
        await message.answer("MFA activation temporarily locked after repeated failures.")
    else:
        await message.answer(
            "MFA verified. Administrator account activated. Use /login to open a session."
            if activated else "MFA verification failed or the account is not awaiting activation."
        )


@admin_dp.message(Command("login"))
async def admin_login(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    try:
        await message.delete()
    except TelegramAPIError:
        logger.warning("Could not delete an administrator login message immediately.")
    if len(parts) != 3:
        await message.answer("Login format: /login PASSWORD TOTP_CODE. The command message is deleted after receipt.")
        return
    factory = get_session_factory()
    async with factory() as session, session.begin():
        if await login_is_locked(session, message.from_user.id):
            locked = True
            user = None
        else:
            locked = False
            user = await authenticate_admin(
                session,
                telegram_user_id=message.from_user.id,
                password=parts[1],
                mfa_code=parts[2],
            )
            if user is None:
                await record_failed_login(session, message.from_user.id)
            else:
                await clear_login_failures(session, message.from_user.id)
    if locked:
        await message.answer("Login temporarily locked after repeated failures. Try again after the lock period.")
    elif user is None:
        await message.answer("Authentication failed. Check your credentials or contact the Super Admin.")
    else:
        await message.answer("Authentication successful. Your administrative session is active for up to 8 hours. Use /dashboard.")


@admin_dp.message(Command("logout"))
async def admin_logout(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    factory = get_session_factory()
    async with factory() as session, session.begin():
        user = await session.scalar(
            select(AdminUser).where(AdminUser.telegram_user_id == message.from_user.id)
        )
        count = await revoke_admin_sessions(session, user.id) if user else 0
    await message.answer("Administrative sessions revoked." if count else "No active administrative session.")


@admin_dp.message(Command("invite"))
async def admin_invite(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Format: /invite TELEGRAM_USER_ID operations_admin|finance_admin|critical_approver")
        return
    try:
        target_id = int(parts[1])
        if target_id <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Invalid Telegram numeric ID.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            inviter = await session.scalar(
                select(AdminUser).where(
                    AdminUser.telegram_user_id == message.from_user.id,
                    AdminUser.status == "active",
                )
            )
            if inviter is None or await active_admin_session(session, message.from_user.id) is None:
                raise ValueError("Authentication required.")
            if not await has_admin_permission(session, inviter.id, "team.invite"):
                raise ValueError("Permission denied.")
            token = await create_admin_invitation(
                session, telegram_user_id=target_id, role_code=parts[2], invited_by=inviter
            )
    except ValueError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        "Invitation created. Share this one-time token with the intended Telegram user. "
        "It expires in 24 hours and is bound to the numeric Telegram ID. Delete this message after sharing the token.\n\n"
        f"<code>{token}</code>",
        parse_mode="HTML",
    )


@admin_dp.message(Command("dashboard"))
async def admin_dashboard(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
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
        "Live database counts. Financial totals and provider readiness are not inferred."
    )
