"""Dedicated Telegram control interface for GR000KdZ administrators."""
from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID

from aiogram import Dispatcher
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from sqlalchemy import desc, func, select

from app.core.database import get_session_factory
from app.core.models import Order, Product, Supplier, TelegramUser
from app.modules.admin.approvals import (
    ApprovalError,
    cast_approval_vote,
    create_approval_request,
    execute_approved_request,
)
from app.modules.admin.models import AdminApprovalRequest, AdminUser
from app.modules.promotions.models import PromoCode
from app.modules.promotions.service import (
    PromoCodeError,
    create_promo_code,
    get_promo_code_stats,
    set_promo_code_status,
)
from app.modules.admin.service import (
    accept_admin_invitation,
    activate_admin_after_mfa,
    active_admin_session,
    authenticate_admin,
    bootstrap_super_admin,
    clear_login_failures,
    create_admin_invitation,
    has_admin_permission,
    login_is_locked,
    record_failed_login,
    revoke_admin_sessions,
    set_admin_attributes,
    set_admin_permission_override,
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



async def _authorized_admin(session, telegram_user_id: int, permission: str) -> AdminUser | None:
    user = await session.scalar(
        select(AdminUser).where(
            AdminUser.telegram_user_id == telegram_user_id,
            AdminUser.status == "active",
        )
    )
    if user is None or await active_admin_session(session, telegram_user_id) is None:
        return None
    if not await has_admin_permission(session, user.id, permission):
        return None
    return user


@admin_dp.message(Command("promos"))
async def admin_promos(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    factory = get_session_factory()
    async with factory() as session:
        user = await _authorized_admin(session, message.from_user.id, "promos.read")
        if user is None:
            await message.answer("Access denied or authentication required.")
            return
        codes = (await session.scalars(
            select(PromoCode).order_by(desc(PromoCode.created_at)).limit(15)
        )).all()
        if not codes:
            await message.answer("No promo codes have been created.")
            return
        rows = []
        for code in codes:
            stats = await get_promo_code_stats(session, code.code)
            rows.append(
                f"{code.code} · {stats['status']} · users {stats['unique_users']} · "
                f"uses {stats['total_uses']} · expiry {stats['expires_at'].isoformat()}"
            )
    await message.answer("GR000KdZ PROMO CODES\n" + "\n".join(rows))


@admin_dp.message(Command("promo-status"))
async def admin_promo_status(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /promo-status CODE")
        return
    factory = get_session_factory()
    async with factory() as session:
        user = await _authorized_admin(session, message.from_user.id, "promos.read")
        if user is None:
            await message.answer("Access denied or authentication required.")
            return
        try:
            stats = await get_promo_code_stats(session, parts[1])
        except PromoCodeError as exc:
            await message.answer(str(exc))
            return
    remaining = "Unlimited" if stats["remaining_uses"] is None else str(stats["remaining_uses"])
    hours = stats["seconds_to_expiry"] // 3600
    discount = (
        f"{stats['discount_value'] / 100:.2f}%"
        if stats["discount_type"] == "percent"
        else f"{stats['discount_value'] / 100:.2f} USD"
    )
    total_discount = f"{stats['total_discount_minor'] / 100:.2f} {stats['currency']}"
    await message.answer(
        f"PROMO: {stats['code']}\\nStatus: {stats['status']}\\n"
        f"Discount: {discount}\\nUnique users: {stats['unique_users']}\\n"
        f"Confirmed uses: {stats['total_uses']}\\nReserved uses: {stats['reserved_uses']}\\n"
        f"Remaining uses: {remaining}\\nTotal discounts: {total_discount}\\n"
        f"Expires: {stats['expires_at'].isoformat()}\\nTime to expiry: {hours} hours"
    )


@admin_dp.message(Command("promo-create"))
async def admin_promo_create(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=7)
    if len(parts) != 8:
        await message.answer(
            "Format: /promo-create CODE percent|fixed VALUE MAX_TOTAL|unlimited "
            "MAX_PER_USER START_ISO EXPIRY_ISO\n"
            "Percent VALUE is a percentage (e.g. 20). Fixed VALUE is USD minor units."
        )
        return
    _, code, discount_type, raw_value, raw_max, raw_per_user, raw_start, raw_expiry = parts
    try:
        if discount_type == "percent":
            value_decimal = Decimal(raw_value)
            if value_decimal <= 0 or value_decimal > 100:
                raise ValueError("Percentage must be between 0 and 100.")
            discount_value = int(value_decimal * 100)
            if Decimal(discount_value) != value_decimal * 100:
                raise ValueError("Percentage supports at most two decimal places.")
        elif discount_type == "fixed":
            discount_value = int(raw_value)
        else:
            raise ValueError("Discount type must be percent or fixed.")
        max_total = None if raw_max.lower() == "unlimited" else int(raw_max)
        max_per_user = int(raw_per_user)
        starts_at = datetime.fromisoformat(raw_start.replace("Z", "+00:00"))
        expires_at = datetime.fromisoformat(raw_expiry.replace("Z", "+00:00"))
        if starts_at.tzinfo is None or expires_at.tzinfo is None:
            raise ValueError("Dates must include a timezone, preferably Z.")
    except (ValueError, InvalidOperation) as exc:
        await message.answer(f"Invalid promo parameters: {exc}")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            user = await _authorized_admin(session, message.from_user.id, "promos.manage")
            if user is None:
                raise PromoCodeError("Access denied or authentication required.")
            promo = await create_promo_code(
                session,
                code=code,
                discount_type=discount_type,
                discount_value=discount_value,
                starts_at=starts_at,
                expires_at=expires_at,
                created_by=user.id,
                max_total_uses=max_total,
                max_uses_per_user=max_per_user,
                activate=False,
            )
    except (PromoCodeError, ValueError) as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        f"Promo code {promo.code} created as DRAFT. It is not available to customers yet. "
        "Production activation requires the approval workflow."
    )


@admin_dp.message(Command("promo-pause"))
async def admin_promo_pause(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /promo-pause CODE")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            user = await _authorized_admin(session, message.from_user.id, "promos.manage")
            if user is None:
                raise PromoCodeError("Access denied or authentication required.")
            promo = await set_promo_code_status(session, code_value=parts[1], status="paused")
    except PromoCodeError as exc:
        await message.answer(str(exc))
        return
    await message.answer(f"Promo code {promo.code} paused.")



@admin_dp.message(Command("promo-activate"))
async def admin_promo_activate(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /promo-activate CODE")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            user = await _authorized_admin(session, message.from_user.id, "promos.manage")
            if user is None:
                raise ApprovalError("Access denied or authentication required.")
            promo = await session.scalar(select(PromoCode).where(PromoCode.code == parts[1].strip().upper()))
            if promo is None:
                raise ApprovalError("Promo code was not found.")
            if promo.status == "active":
                raise ApprovalError("Promo code is already active.")
            request = await create_approval_request(
                session,
                requester=user,
                action_code="promo.activate",
                resource_type="promo_code",
                resource_id=promo.code,
                payload={"promo_code_id": str(promo.id)},
            )
    except (ApprovalError, ValueError) as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        f"Activation request created for {promo.code}.\n"
        f"Request ID: <code>{request.id}</code>\n"
        "Two different authorized administrators must approve it. The requester cannot vote.",
        parse_mode="HTML",
    )


@admin_dp.message(Command("approvals"))
async def admin_approvals(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    factory = get_session_factory()
    async with factory() as session:
        user = await _authorized_admin(session, message.from_user.id, "approvals.read")
        if user is None:
            await message.answer("Access denied or authentication required.")
            return
        requests = (await session.scalars(
            select(AdminApprovalRequest)
            .where(AdminApprovalRequest.status.in_(("pending", "approved")))
            .order_by(AdminApprovalRequest.created_at.desc())
            .limit(20)
        )).all()
    if not requests:
        await message.answer("No pending or approved administrative requests.")
        return
    rows = [
        f"{item.id} · {item.action_code} · {item.status} · {item.resource_type}:{item.resource_id}"
        for item in requests
    ]
    await message.answer("APPROVAL CENTER\n" + "\n".join(rows))


@admin_dp.message(Command("approve"))
async def admin_approve(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /approve REQUEST_UUID")
        return
    try:
        request_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid approval request ID.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            user = await _authorized_admin(session, message.from_user.id, "approvals.decide")
            if user is None:
                raise ApprovalError("Access denied or authentication required.")
            request = await cast_approval_vote(
                session, request_id=request_id, approver=user, decision="approve"
            )
    except ApprovalError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        "Approval request expired; no vote was recorded."
        if request.status == "expired"
        else f"Vote recorded. Request status: {request.status}."
    )


@admin_dp.message(Command("reject"))
async def admin_reject(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 2:
        await message.answer("Format: /reject REQUEST_UUID [REASON]")
        return
    try:
        request_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid approval request ID.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            user = await _authorized_admin(session, message.from_user.id, "approvals.decide")
            if user is None:
                raise ApprovalError("Access denied or authentication required.")
            request = await cast_approval_vote(
                session,
                request_id=request_id,
                approver=user,
                decision="reject",
                reason=parts[2] if len(parts) == 3 else None,
            )
    except ApprovalError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        "Approval request expired; no vote was recorded."
        if request.status == "expired"
        else f"Rejection recorded. Request status: {request.status}."
    )


@admin_dp.message(Command("approval-execute"))
async def admin_approval_execute(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /approval-execute REQUEST_UUID")
        return
    try:
        request_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid approval request ID.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            user = await _authorized_admin(session, message.from_user.id, "approvals.execute")
            if user is None:
                raise ApprovalError("Only a Super Admin can execute approved actions.")
            request = await execute_approved_request(session, request_id=request_id, executor=user)
    except ApprovalError as exc:
        await message.answer(str(exc))
        return
    await message.answer(f"Approved action executed. Request status: {request.status}.")



@admin_dp.message(Command("admin-attributes"))
async def admin_set_attributes(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer(
            'Format: /admin-attributes TELEGRAM_ID JSON. '
            'Keys: allowed_environments, allowed_countries, allowed_resource_types, max_approval_amount_minor.'
        )
        return
    try:
        target_telegram_id = int(parts[1])
        attributes = json.loads(parts[2])
        if target_telegram_id <= 0 or not isinstance(attributes, dict):
            raise ValueError("Invalid Telegram ID or JSON object.")
    except (ValueError, json.JSONDecodeError) as exc:
        await message.answer(f"Invalid attributes: {exc}")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            actor = await _authorized_admin(session, message.from_user.id, "security.manage")
            if actor is None:
                raise ValueError("Only an authorized Super Admin can manage ABAC attributes.")
            target = await session.scalar(
                select(AdminUser).where(AdminUser.telegram_user_id == target_telegram_id)
            )
            if target is None:
                raise ValueError("Administrator was not found.")
            record = await set_admin_attributes(
                session, user_id=target.id, attributes=attributes, updated_by=actor
            )
    except ValueError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        f"ABAC attributes updated for Telegram ID {target_telegram_id}. "
        f"Active scope keys: {', '.join(sorted(record.attributes)) or 'none'}."
    )


@admin_dp.message(Command("permission-set"))
async def admin_set_permission(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=3)
    if len(parts) != 4:
        await message.answer("Format: /permission-set TELEGRAM_ID PERMISSION_CODE allow|deny")
        return
    try:
        target_telegram_id = int(parts[1])
        if target_telegram_id <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Invalid Telegram numeric ID.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            actor = await _authorized_admin(session, message.from_user.id, "team.manage")
            if actor is None:
                raise ValueError("Only an authorized Super Admin can change individual permissions.")
            target = await session.scalar(
                select(AdminUser).where(AdminUser.telegram_user_id == target_telegram_id)
            )
            if target is None:
                raise ValueError("Administrator was not found.")
            record = await set_admin_permission_override(
                session,
                user_id=target.id,
                permission_code=parts[2],
                effect=parts[3],
                updated_by=actor,
            )
    except ValueError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        f"Permission override saved: {parts[2]} = {record.effect} for Telegram ID {target_telegram_id}."
    )
