"""Dedicated Telegram control interface for GR000KdZ administrators."""
from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID

from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import desc, func, select, update

from app.core.config import settings
from app.core.database import database_schema_is_ready, get_session_factory
from app.core.models import (
    AgentApplication,
    AuditEvent,
    DigitalDeliveryOutbox,
    LedgerAccount,
    LedgerEntry,
    LedgerTransaction,
    LoyaltyLedgerEntry,
    Order,
    Product,
    Referral,
    RewardRedemption,
    Supplier,
    SupplierOffer,
    TelegramUser,
)
from app.core.order_guardian import (
    InvalidOrderTransition,
    OrderTransitionAuthorizationError,
    validate_order_transition,
)
from app.modules.admin.approvals import (
    ApprovalError,
    cast_approval_vote,
    create_approval_request,
    execute_approved_request,
)
from app.modules.admin.models import (
    AdminApprovalRequest,
    AdminAuditLog,
    AdminAuthAttempt,
    AdminInvitation,
    AdminSession,
    AdminUser,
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
from app.modules.digital_delivery.service import reconcile_digital_delivery_ledger
from app.modules.integrations.models import (
    IntegrationProvider,
    IntegrationSecret,
    IntegrationTestRun,
)
from app.modules.integrations.service import (
    ProviderError,
    create_provider,
    disable_provider,
    get_provider_config_history,
    list_providers,
    test_provider_connection,
    update_provider_config,
    upsert_provider_secret,
)
from app.modules.loyalty.service import apply_agent_review, review_redemption
from app.modules.marketing.models import MarketingContentDraft
from app.modules.marketing.service import MarketingError, content_digest, create_ai_channel_draft
from app.modules.notifications.models import NotificationDelivery
from app.modules.notifications.service import deliver_telegram_notification
from app.modules.products.service import PRODUCT_TYPES, product_publication_error
from app.modules.promotions.models import PromoCampaign, PromoCode
from app.modules.promotions.service import (
    PromoCodeError,
    create_promo_code,
    get_promo_code_stats,
    set_promo_code_status,
)
from app.modules.support.models import SupportTicket
from app.modules.support.service import (
    SupportError,
    add_admin_ticket_message,
    get_support_ticket,
    list_support_tickets,
    set_ticket_status,
)

logger = logging.getLogger(__name__)
admin_dp = Dispatcher()


async def _delete_sensitive_admin_message(message: Message, failure_message: str) -> bool:
    try:
        await message.delete()
    except TelegramAPIError:
        logger.warning("Sensitive administrator command could not be deleted; operation aborted.")
        await message.answer(failure_message)
        return False
    return True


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
    if not await _delete_sensitive_admin_message(
        message, "Bootstrap message could not be deleted. No administrator account was created; retry."
    ):
        return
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
        "then send /verify-mfa CODE. Delete this message after enrolling the authenticator; do not share this secret.\n"
        f"TOTP secret: <code>{mfa_secret}</code>",
        parse_mode="HTML",
    )


@admin_dp.message(Command("accept"))
async def admin_accept_invitation(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if not await _delete_sensitive_admin_message(
        message, "Invitation command could not be deleted. No invitation was accepted; retry."
    ):
        return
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
        "then send /verify-mfa CODE. Do not share this secret.\n"
        f"TOTP secret: <code>{mfa_secret}</code>",
        parse_mode="HTML",
    )


@admin_dp.message(Command("verify-mfa"))
async def admin_verify_mfa(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    if not await _delete_sensitive_admin_message(
        message, "MFA command could not be deleted. No verification was performed; retry."
    ):
        return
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
    if not await _delete_sensitive_admin_message(
        message, "Login command could not be deleted. No session was created; retry."
    ):
        return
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
        "It expires in 24 hours and is bound to the numeric Telegram ID. Delete this message after sharing the token.\n"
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
        f"PROMO: {stats['code']}\n"
        f"Status: {stats['status']}\n"
        f"Discount: {discount}\n"
        f"Unique users: {stats['unique_users']}\n"
        f"Confirmed uses: {stats['total_uses']}\n"
        f"Reserved uses: {stats['reserved_uses']}\n"
        f"Remaining uses: {remaining}\n"
        f"Total discounts: {total_discount}\n"
        f"Expires: {stats['expires_at'].isoformat()}\n"
        f"Time to expiry: {hours} hours"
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
        starts_at = datetime.fromisoformat(raw_start)
        expires_at = datetime.fromisoformat(raw_expiry)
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
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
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



@admin_dp.message(Command("ai-draft"))
async def admin_ai_channel_draft(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /ai-draft Describe the exact product/service facts to include.")
        return
    if not settings.telegram_channel_username:
        await message.answer("TELEGRAM_CHANNEL_USERNAME is not configured; no draft was created.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            user = await _authorized_admin(session, message.from_user.id, "system.configure")
            if user is None:
                raise MarketingError("Access denied or authentication required.")
            draft = await create_ai_channel_draft(
                session,
                brief=parts[1],
                channel_username=settings.telegram_channel_username,
                created_by=user,
            )
    except MarketingError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        f"AI draft created: {draft.id}\n"
        f"Status: DRAFT — not published.\n\n{draft.content[:2800]}"
    )


@admin_dp.message(Command("channel-drafts"))
async def admin_channel_drafts(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    factory = get_session_factory()
    async with factory() as session:
        user = await _authorized_admin(session, message.from_user.id, "system.read")
        if user is None:
            await message.answer("Access denied or authentication required.")
            return
        drafts = (await session.scalars(
            select(MarketingContentDraft)
            .order_by(desc(MarketingContentDraft.created_at))
            .limit(10)
        )).all()
    if not drafts:
        await message.answer("No channel content drafts.")
        return
    lines = [
        f"{item.id} · {item.status.upper()} · {item.channel_username} · {item.created_at:%Y-%m-%d %H:%M UTC}"
        for item in drafts
    ]
    await message.answer("LATEST CHANNEL DRAFTS\n" + "\n".join(lines))


@admin_dp.message(Command("channel-edit"))
async def admin_channel_edit(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Format: /channel-edit DRAFT_UUID REVISED_CONTENT")
        return
    try:
        draft_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid draft ID.")
        return
    revised = parts[2].strip()
    if not 1 <= len(revised) <= 3500:
        await message.answer("Revised content must contain 1–3500 characters.")
        return
    factory = get_session_factory()
    async with factory() as session, session.begin():
        user = await _authorized_admin(session, message.from_user.id, "system.configure")
        draft = await session.scalar(
            select(MarketingContentDraft)
            .where(MarketingContentDraft.id == draft_id)
            .with_for_update()
        )
        if user is None or draft is None or draft.status != "draft":
            await message.answer("Access denied or draft is not editable.")
            return
        draft.content = revised
        draft.content_hash = content_digest(revised)
        session.add(AdminAuditLog(
            actor_id=user.id,
            action_code="marketing.content.edited",
            resource_type="marketing_content_draft",
            resource_id=str(draft.id),
            event_metadata={"content_hash": draft.content_hash},
        ))
    await message.answer("Draft updated. Any earlier approval request must not be reused; request approval again.")


@admin_dp.message(Command("channel-approve"))
async def admin_channel_approve(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /channel-approve DRAFT_UUID")
        return
    try:
        draft_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid draft ID.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            user = await _authorized_admin(session, message.from_user.id, "system.configure")
            draft = await session.scalar(
                select(MarketingContentDraft)
                .where(MarketingContentDraft.id == draft_id)
                .with_for_update()
            )
            if user is None or draft is None or draft.status != "draft":
                raise ApprovalError("Access denied or draft is not awaiting approval.")
            request = await create_approval_request(
                session,
                requester=user,
                action_code="channel.approve",
                resource_type="marketing_content_draft",
                resource_id=str(draft.id),
                payload={
                    "draft_id": str(draft.id),
                    "content_hash": draft.content_hash,
                    "channel_username": draft.channel_username,
                },
            )
    except ApprovalError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        f"Two-person approval requested. Request ID: <code>{request.id}</code>. "
        "The requester cannot approve their own request.",
        parse_mode="HTML",
    )


@admin_dp.message(Command("channel-publish"))
async def admin_channel_publish(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /channel-publish DRAFT_UUID")
        return
    try:
        draft_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid draft ID.")
        return
    if not settings.channel_publishing_enabled:
        await message.answer("Channel publishing is disabled by the production feature gate.")
        return
    channel = settings.telegram_channel_username or ""
    if (
        not settings.telegram_bot_token
        or not re.fullmatch(r"@[A-Za-z0-9_]{5,32}", channel)
    ):
        await message.answer("Channel publishing credentials or destination are not configured.")
        return

    factory = get_session_factory()
    async with factory() as session, session.begin():
        user = await _authorized_admin(session, message.from_user.id, "system.configure")
        draft = await session.scalar(
            select(MarketingContentDraft)
            .where(MarketingContentDraft.id == draft_id)
            .with_for_update()
        )
        if user is None or draft is None:
            await message.answer("Access denied or draft not found.")
            return
        if draft.status != "approved":
            await message.answer("The draft must pass two-person approval before publishing.")
            return
        if draft.channel_username != channel:
            await message.answer("Saved draft destination differs from the configured official channel.")
            return
        if content_digest(draft.content) != draft.content_hash:
            await message.answer("Draft content integrity check failed; publication is blocked.")
            return
        publisher_id = user.id
        draft.status = "publishing"
        draft.publish_attempted_at = datetime.now(UTC)
        content = draft.content
        session.add(AdminAuditLog(
            actor_id=user.id,
            action_code="marketing.content.publish_started",
            resource_type="marketing_content_draft",
            resource_id=str(draft.id),
            event_metadata={"channel_username": channel, "content_hash": draft.content_hash},
        ))

    bot = None
    try:
        bot = Bot(token=settings.telegram_bot_token)
        sent = await bot.send_message(
            chat_id=channel,
            text=content,
            disable_web_page_preview=True,
        )
    except (TelegramAPIError, TimeoutError, OSError, ValueError) as exc:
        logger.error(
            "Telegram channel publish outcome unknown for draft %s (%s)",
            draft_id,
            type(exc).__name__,
        )
        async with factory() as session, session.begin():
            draft = await session.scalar(
                select(MarketingContentDraft)
                .where(MarketingContentDraft.id == draft_id)
                .with_for_update()
            )
            if draft is not None and draft.status == "publishing":
                draft.status = "publish_unknown"
                draft.publish_error_code = type(exc).__name__[:64]
                session.add(AdminAuditLog(
                    actor_id=publisher_id,
                    action_code="marketing.content.publish_unknown",
                    resource_type="marketing_content_draft",
                    resource_id=str(draft.id),
                    event_metadata={"error_type": type(exc).__name__},
                ))
        await message.answer(
            "Telegram did not return a definitive result. Draft marked PUBLISH_UNKNOWN; "
            "automatic retry is blocked. Check the channel before recovery."
        )
        return
    finally:
        if bot is not None:
            await bot.session.close()

    async with factory() as session, session.begin():
        draft = await session.scalar(
            select(MarketingContentDraft)
            .where(MarketingContentDraft.id == draft_id)
            .with_for_update()
        )
        if draft is None or draft.status != "publishing":
            await message.answer("Telegram sent the message, but the draft state requires manual reconciliation.")
            return
        draft.status = "published"
        draft.telegram_message_id = sent.message_id
        draft.published_at = datetime.now(UTC)
        session.add(AdminAuditLog(
            actor_id=publisher_id,
            action_code="marketing.content.published",
            resource_type="marketing_content_draft",
            resource_id=str(draft.id),
            event_metadata={
                "channel_username": channel,
                "telegram_message_id": sent.message_id,
                "content_hash": draft.content_hash,
            },
        ))
    await message.answer(
        f"Published successfully to {channel}. Message ID: {sent.message_id}. "
        f"https://t.me/{channel.lstrip('@')}/{sent.message_id}"
    )


ADMIN_SECTIONS = (
    ("dashboard", "Dashboard", "dashboard.read"),
    ("users", "Customers", "users.read"),
    ("products", "Products", "products.read"),
    ("suppliers", "Suppliers", "suppliers.read"),
    ("orders", "Orders", "orders.read"),
    ("payments", "Payments", "payments.read"),
    ("promos", "Promo Codes", "promos.read"),
    ("campaigns", "Campaigns", "promos.read"),
    ("referrals", "Referrals & VIP", "referrals.read"),
    ("finance", "Finance", "finance.read"),
    ("team", "Team & Access", "team.read"),
    ("approvals", "Approval Center", "approvals.read"),
    ("security", "Security", "security.read"),
    ("audit", "Audit Logs", "security.read"),
    ("integrations", "Provider Integrations", "system.read"),
    ("ai", "AI Content & Providers", "system.read"),
    ("channel", "Official Channel Publishing", "system.read"),
    ("config", "Configuration", "system.read"),
    ("health", "System Health", "system.read"),
    ("notifications", "Notifications", "notifications.read"),
    ("support", "Customer Support", "support.read"),
)


def _panel_keyboard(sections: list[tuple[str, str, str]]) -> InlineKeyboardMarkup:
    buttons = [
        InlineKeyboardButton(text=label, callback_data=f"admin:{key}")
        for key, label, _permission in sections
    ]
    rows = [buttons[index:index + 2] for index in range(0, len(buttons), 2)]
    return InlineKeyboardMarkup(inline_keyboard=rows)


@admin_dp.message(Command("panel"))
async def admin_panel(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    factory = get_session_factory()
    async with factory() as session:
        user = await _authorized_admin(session, message.from_user.id, "dashboard.read")
        if user is None:
            await message.answer("Authentication required. Use /login.")
            return
        visible = []
        for section in ADMIN_SECTIONS:
            if await has_admin_permission(session, user.id, section[2]):
                visible.append(section)
    await message.answer(
        "GR000KdZ · ADMIN CONTROL CENTER\nSelect an administrative domain:",
        reply_markup=_panel_keyboard(visible),
    )


@admin_dp.callback_query(F.data.startswith("admin:"))
async def admin_panel_section(callback: CallbackQuery) -> None:
    if callback.from_user is None or callback.message is None or callback.message.chat.type != "private":
        await callback.answer("Private administrator chat required.", show_alert=True)
        return
    section_key = (callback.data or "").split(":", maxsplit=1)[1]
    factory = get_session_factory()
    if section_key == "panel":
        async with factory() as session:
            user = await _authorized_admin(session, callback.from_user.id, "dashboard.read")
            if user is None:
                await callback.answer("Authentication required.", show_alert=True)
                return
            visible = [item for item in ADMIN_SECTIONS if await has_admin_permission(session, user.id, item[2])]
        await callback.message.edit_text(
            "GR000KdZ · ADMIN CONTROL CENTER\nSelect an administrative domain:",
            reply_markup=_panel_keyboard(visible),
        )
        await callback.answer()
        return
    section = next((item for item in ADMIN_SECTIONS if item[0] == section_key), None)
    if section is None:
        await callback.answer("Unknown administrative section.", show_alert=True)
        return
    async with factory() as session:
        user = await _authorized_admin(session, callback.from_user.id, section[2])
        if user is None:
            await callback.answer("Permission denied.", show_alert=True)
            return
        now = datetime.now(UTC)
        body = ""
        if section_key == "dashboard":
            counts = {
                "Customers": await session.scalar(select(func.count()).select_from(TelegramUser)) or 0,
                "Products": await session.scalar(select(func.count()).select_from(Product)) or 0,
                "Suppliers": await session.scalar(select(func.count()).select_from(Supplier)) or 0,
                "Orders": await session.scalar(select(func.count()).select_from(Order)) or 0,
                "Pending approvals": await session.scalar(select(func.count()).select_from(AdminApprovalRequest).where(AdminApprovalRequest.status == "pending")) or 0,
            }
            body = "\n".join(f"{key}: {value}" for key, value in counts.items())
        elif section_key == "users":
            total = await session.scalar(select(func.count()).select_from(TelegramUser)) or 0
            vip = await session.scalar(select(func.count()).select_from(TelegramUser).where(TelegramUser.vip_level > 0)) or 0
            agents = await session.scalar(select(func.count()).select_from(TelegramUser).where(TelegramUser.agent_status == "approved")) or 0
            body = f"Registered customers: {total}\nVIP customers: {vip}\nApproved agents: {agents}"
        elif section_key == "products":
            rows = (await session.execute(select(Product.status, func.count()).group_by(Product.status))).all()
            body = "Products by status:\n" + ("\n".join(f"{status}: {count}" for status, count in rows) or "No products")
        elif section_key == "suppliers":
            total = await session.scalar(select(func.count()).select_from(Supplier)) or 0
            active = await session.scalar(select(func.count()).select_from(Supplier).where(Supplier.active.is_(True))) or 0
            offers = await session.scalar(select(func.count()).select_from(SupplierOffer).where(SupplierOffer.status == "verified")) or 0
            supplier_providers = (await session.scalars(
                select(IntegrationProvider).where(IntegrationProvider.category == "supplier")
            )).all()
            provider_lines = "\n".join(
                f"{item.provider_code}/{item.environment}: {item.status}" for item in supplier_providers
            ) or "No supplier adapters connected"
            body = f"Supplier records: {total}\nActive suppliers: {active}\nVerified offers: {offers}\nProvider adapters:\n{provider_lines}"
        elif section_key == "orders":
            rows = (await session.execute(select(Order.status, func.count()).group_by(Order.status))).all()
            body = "Orders by lifecycle state:\n" + ("\n".join(f"{status}: {count}" for status, count in rows) or "No orders")
        elif section_key == "payments":
            rows = (await session.execute(select(Order.payment_status, func.count()).group_by(Order.payment_status))).all()
            payment_providers = (await session.scalars(
                select(IntegrationProvider).where(IntegrationProvider.category == "payment")
            )).all()
            active_production_provider = any(
                item.environment == "production" and item.status == "active" for item in payment_providers
            )
            provider_lines = "\n".join(
                f"{item.provider_code}/{item.environment}: {item.status}" for item in payment_providers
            ) or "No payment provider registered"
            capture_ready = settings.payments_ready and active_production_provider
            body = (
                f"Checkout readiness: {'READY' if capture_ready else 'DISABLED'}\n"
                f"Global kill switch: {'ON' if settings.payments_enabled else 'OFF'}\n"
                f"Ledger capture gate: {'READY' if settings.payments_ready else 'BLOCKED'}\n"
                + "\n".join(f"{status}: {count}" for status, count in rows)
                + "\nProviders:\n" + provider_lines
            )
        elif section_key == "promos":
            codes = (await session.scalars(select(PromoCode).order_by(desc(PromoCode.created_at)).limit(8))).all()
            if not codes:
                body = "No promo codes created."
            else:
                lines = []
                for promo in codes:
                    stats = await get_promo_code_stats(session, promo.code)
                    lines.append(f"{promo.code}: {stats['status']} · users {stats['unique_users']} · uses {stats['total_uses']} · expires {stats['expires_at'].date()}")
                body = "\n".join(lines)
        elif section_key == "campaigns":
            rows = (await session.execute(select(PromoCampaign.status, func.count()).group_by(PromoCampaign.status))).all()
            body = "Campaigns by status:\n" + ("\n".join(f"{status}: {count}" for status, count in rows) or "No campaigns")
        elif section_key == "referrals":
            referrals = await session.scalar(select(func.count()).select_from(Referral)) or 0
            rewards = await session.scalar(select(func.count()).select_from(RewardRedemption)) or 0
            vip = await session.scalar(select(func.count()).select_from(TelegramUser).where(TelegramUser.vip_level > 0)) or 0
            body = f"Referral records: {referrals}\nReward redemptions: {rewards}\nVIP customers: {vip}"
        elif section_key == "finance":
            accounts = await session.scalar(select(func.count()).select_from(LedgerAccount)) or 0
            transactions = await session.scalar(select(func.count()).select_from(LedgerTransaction)) or 0
            reconciliation = await session.scalar(
                select(func.count()).select_from(DigitalDeliveryOutbox).where(
                    DigitalDeliveryOutbox.last_error == "ledger_reconciliation_required"
                )
            ) or 0
            body = (
                f"Ledger accounts: {accounts}\nLedger transactions: {transactions}\n"
                f"Delivery ledger reconciliations pending: {reconciliation}\n"
                "Live payment capture remains gated by the accounting readiness controls."
            )
        elif section_key == "team":
            admins = await session.scalar(select(func.count()).select_from(AdminUser)) or 0
            active = await session.scalar(select(func.count()).select_from(AdminUser).where(AdminUser.status == "active")) or 0
            invitations = await session.scalar(select(func.count()).select_from(AdminInvitation).where(AdminInvitation.status == "pending")) or 0
            body = f"Administrator accounts: {admins}\nActive administrators: {active}\nPending invitations: {invitations}"
        elif section_key == "approvals":
            rows = (await session.execute(select(AdminApprovalRequest.status, func.count()).group_by(AdminApprovalRequest.status))).all()
            body = "Approval requests:\n" + ("\n".join(f"{status}: {count}" for status, count in rows) or "No approval requests")
        elif section_key == "security":
            active_sessions = await session.scalar(select(func.count()).select_from(AdminSession).where(AdminSession.revoked_at.is_(None), AdminSession.expires_at > now)) or 0
            locked = await session.scalar(select(func.count()).select_from(AdminAuthAttempt).where(AdminAuthAttempt.locked_until > now)) or 0
            body = f"Active admin sessions: {active_sessions}\nLocked identities: {locked}\nMFA is required for active administrator accounts."
        elif section_key == "audit":
            logs = (await session.scalars(select(AdminAuditLog).order_by(desc(AdminAuditLog.created_at)).limit(10))).all()
            body = "Recent administrative events:\n" + ("\n".join(f"{item.created_at.isoformat()} · {item.action_code} · {item.resource_type}" for item in logs) or "No audit events")
        elif section_key == "integrations":
            providers = await list_providers(session)
            rows = []
            for provider in providers:
                latest = await session.scalar(
                    select(IntegrationTestRun)
                    .where(IntegrationTestRun.provider_id == provider.id)
                    .order_by(desc(IntegrationTestRun.created_at))
                    .limit(1)
                )
                rows.append(
                    f"{provider.provider_code}/{provider.environment}: {provider.status} "
                    f"v{provider.config_version} · test {latest.status if latest else 'not-tested'}"
                )
            body = "\n".join(rows) or "No provider connections registered."
        elif section_key == "config":
            provider_count = await session.scalar(select(func.count()).select_from(IntegrationProvider)) or 0
            active_provider_count = await session.scalar(
                select(func.count()).select_from(IntegrationProvider).where(IntegrationProvider.status == "active")
            ) or 0
            body = (
                f"Store Telegram bot: {'configured' if settings.telegram_bot_token else 'not configured'}\n"
                f"Admin Telegram bot: {'configured' if settings.admin_telegram_bot_token else 'not configured'}\n"
                f"Provider Secret Vault: {'configured' if settings.provider_secret_encryption_key else 'not configured'}\n"
                f"Registered providers: {provider_count}\nActive providers: {active_provider_count}\n"
                f"Payment checkout: {'ready' if settings.payments_ready else 'disabled'}\n"
                "Provider credentials are encrypted and never displayed in this panel."
            )
        elif section_key == "health":
            ready = await database_schema_is_ready()
            body = f"Database schema readiness: {'READY' if ready else 'NOT READY'}\nAdmin webhook: {'configured' if settings.admin_telegram_bot_token and settings.admin_telegram_webhook_secret else 'not configured'}"
        elif section_key == "ai":
            ai_providers = (await session.scalars(
                select(IntegrationProvider)
                .where(IntegrationProvider.category == "ai")
                .order_by(IntegrationProvider.provider_code, IntegrationProvider.environment)
            )).all()
            if ai_providers:
                lines = []
                for item in ai_providers:
                    latest = await session.scalar(
                        select(IntegrationTestRun)
                        .where(IntegrationTestRun.provider_id == item.id)
                        .order_by(desc(IntegrationTestRun.created_at))
                        .limit(1)
                    )
                    lines.append(
                        f"{item.provider_code}/{item.environment}: {item.status}; "
                        f"model={item.config.get('model', 'unset')}; "
                        f"API key={'stored' if latest and latest.status == 'passed' else 'not verified'}"
                    )
                provider_summary = "\n".join(lines)
            else:
                provider_summary = "No AI providers configured."
            body = (
                "AI CONTENT PROVIDERS\n" + provider_summary
                + "\n\nSecure setup (Super Admin / system.configure):"
                + "\n1. /provider-add openai ai openai_compatible production"
                + '\n2. /provider-config openai production {"api_base_url":"https://api.openai.com/v1","model":"gpt-4.1-mini"}'
                + "\n3. /provider-secret openai production API_KEY YOUR_KEY"
                + "\n4. /provider-test openai production"
                + "\n5. /provider-activate openai production (two-person approval)"
                + "\nThe key is encrypted at rest and never displayed."
                + "\nUse /ai-draft BRIEF to create a review-only draft, then /channel-drafts to inspect it."
            )
        elif section_key == "channel":
            rows = (await session.execute(
                select(MarketingContentDraft.status, func.count())
                .group_by(MarketingContentDraft.status)
            )).all()
            counts = "\n".join(f"{status}: {count}" for status, count in rows) or "No channel drafts."
            body = (
                f"Official channel: {settings.telegram_channel_username or 'not configured'}\n"
                f"Publishing gate: {'ENABLED' if settings.channel_publishing_enabled else 'DISABLED'}\n"
                f"Drafts by state:\n{counts}\n\n"
                "Workflow: /ai-draft BRIEF → /channel-drafts → /channel-approve DRAFT_UUID "
                "→ two independent approvals → /approval-execute REQUEST_UUID "
                "→ /channel-publish DRAFT_UUID.\n"
                "Publishing is manual, never automatic. Unknown outcomes are not retried automatically."
            )
        elif section_key == "notifications":
            rows = (await session.execute(
                select(NotificationDelivery.status, func.count()).group_by(NotificationDelivery.status)
            )).all()
            summary = "\n".join(f"{status}: {count}" for status, count in rows) or "No notification deliveries recorded."
            recent = (await session.scalars(
                select(NotificationDelivery).order_by(desc(NotificationDelivery.created_at)).limit(5)
            )).all()
            recent_lines = "\n".join(
                f"{item.id} · {item.status} · recipient {item.recipient_telegram_id}" for item in recent
            ) or "No recent deliveries."
            body = f"Delivery status:\n{summary}\n\nRecent deliveries:\n{recent_lines}\n\nUse /notifications for the latest 20 records."
        elif section_key == "support":
            rows = (await session.execute(
                select(SupportTicket.status, func.count()).group_by(SupportTicket.status)
            )).all()
            summary = "\n".join(f"{status}: {count}" for status, count in rows) or "No support tickets."
            body = f"Support ticket queue:\n{summary}\n\nUse /support-queue, /support-ticket UUID, /support-reply UUID MESSAGE, /support-assign UUID ADMIN_TELEGRAM_ID, /support-priority UUID low|normal|high|urgent, and /support-close UUID."
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="← Admin Home", callback_data="admin:panel")]
    ])
    await callback.message.edit_text(
        f"GR000KdZ · {section[1]}\n\n{body}",
        reply_markup=keyboard,
    )
    await callback.answer()



def _provider_permission(category: str) -> str:
    if category == "payment":
        return "payments.configure"
    if category == "ai":
        return "system.configure"
    return "suppliers.manage"


def _provider_status_fields(
    provider: IntegrationProvider,
    *,
    secret_names: set[str],
    test_status: str,
    payments_enabled: bool,
) -> dict[str, str]:
    required = {"API_KEY", "IPN_SECRET"} if provider.adapter_code == "nowpayments" else {"API_KEY"}
    credentials = "complete" if required.issubset(secret_names) else "missing"
    ready = credentials == "complete" and test_status == "passed" and provider.status in {"tested", "active"}
    result = {
        "credentials": credentials,
        "readiness": "ready" if ready else "not-ready",
    }
    if provider.category == "payment":
        result["engine"] = "enabled" if payments_enabled else "disabled"
        if provider.environment == "sandbox":
            result["live_collection"] = "not-applicable-sandbox"
        else:
            result["live_collection"] = "authorized" if provider.status == "active" and ready else "not-authorized"
    return result


@admin_dp.message(Command("providers"))
async def admin_providers(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    factory = get_session_factory()
    async with factory() as session:
        user = await _authorized_admin(session, message.from_user.id, "system.read")
        if user is None:
            await message.answer("Access denied or authentication required.")
            return
        providers = await list_providers(session)
        rows = []
        for provider in providers:
            latest = await session.scalar(
                select(IntegrationTestRun)
                .where(IntegrationTestRun.provider_id == provider.id)
                .order_by(desc(IntegrationTestRun.created_at))
                .limit(1)
            )
            test_status = latest.status if latest else "not-tested"
            secret_names = set((await session.scalars(
                select(IntegrationSecret.secret_name).where(
                    IntegrationSecret.provider_id == provider.id
                )
            )).all())
            fields = _provider_status_fields(
                provider,
                secret_names=secret_names,
                test_status=test_status,
                payments_enabled=settings.payments_enabled,
            )
            payment_state = (
                f" · engine: {fields['engine']} · live collection: {fields['live_collection']}"
                if provider.category == "payment" else ""
            )
            rows.append(
                f"{provider.provider_code} · {provider.category} · {provider.environment} · "
                f"keys: {fields['credentials']} · connection: {test_status} · "
                f"readiness: {fields['readiness']} · activation: {provider.status}"
                f"{payment_state} · v{provider.config_version}"
            )
    await message.answer("INTEGRATION PROVIDERS\n" + ("\n".join(rows) if rows else "No providers registered."))


@admin_dp.message(Command("provider-add"))
async def admin_provider_add(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=4)
    if len(parts) != 5:
        await message.answer("Format: /provider-add CODE payment|supplier|ai ADAPTER sandbox|production")
        return
    _, code, category, adapter_code, environment = parts
    permission = _provider_permission(category)
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            user = await _authorized_admin(session, message.from_user.id, permission)
            if user is None:
                raise ProviderError("Access denied or authentication required.")
            provider = await create_provider(
                session,
                provider_code=code,
                display_name=code.replace("_", " ").title(),
                category=category,
                adapter_code=adapter_code,
                environment=environment,
                created_by=user,
            )
    except ProviderError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        f"Provider {provider.provider_code} ({environment}) created as DRAFT. "
        + (
            "Store API_KEY with /provider-secret, then run /provider-test. AI provider activation requires two-person approval."
            if category == "ai"
            else "Add API_KEY and IPN_SECRET with /provider-secret; the HTTPS callback is derived from PUBLIC_API_BASE_URL. Then run /provider-test."
        )
    )


@admin_dp.message(Command("provider-config"))
async def admin_provider_config(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=3)
    if len(parts) != 4:
        await message.answer("Format: /provider-config CODE sandbox|production JSON")
        return
    _, code, environment, raw_config = parts
    try:
        config = json.loads(raw_config)
        if not isinstance(config, dict):
            raise TypeError("Configuration must be a JSON object.")
    except (ValueError, json.JSONDecodeError) as exc:
        await message.answer(f"Invalid provider configuration: {exc}")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            provider = await session.scalar(
                select(IntegrationProvider).where(
                    IntegrationProvider.provider_code == code.lower(),
                    IntegrationProvider.environment == environment,
                )
            )
            if provider is None:
                raise ProviderError("Provider was not found.")
            user = await _authorized_admin(
                session, message.from_user.id, _provider_permission(provider.category)
            )
            if user is None:
                raise ProviderError("Access denied or authentication required.")
            provider = await update_provider_config(
                session,
                provider_code=code,
                environment=environment,
                config=config,
                updated_by=user,
            )
    except ProviderError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        f"Provider configuration updated for {provider.provider_code}. "
        "Its status was reset to DRAFT and a new connection test is required."
    )


@admin_dp.message(Command("provider-secret"))
async def admin_provider_secret(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    raw_text = message.text or ""
    parts = raw_text.split(maxsplit=4)
    if not await _delete_sensitive_admin_message(
        message, "Credential message could not be deleted. No secret was stored; retry securely."
    ):
        return
    if len(parts) != 5:
        await message.answer("Format: /provider-secret CODE sandbox|production API_KEY|IPN_SECRET VALUE (AI adapters accept API_KEY only)")
        return
    _, code, environment, secret_name, secret_value = parts
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            provider = await session.scalar(
                select(IntegrationProvider).where(
                    IntegrationProvider.provider_code == code.lower(),
                    IntegrationProvider.environment == environment,
                )
            )
            if provider is None:
                raise ProviderError("Provider was not found.")
            user = await _authorized_admin(
                session, message.from_user.id, _provider_permission(provider.category)
            )
            if user is None:
                raise ProviderError("Access denied or authentication required.")
            await upsert_provider_secret(
                session,
                provider_code=code,
                environment=environment,
                secret_name=secret_name.upper(),
                secret_value=secret_value,
                updated_by=user,
            )
    except ProviderError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        f"Credential {secret_name.upper()} encrypted and stored for {code} ({environment}). "
        "The provider was reset to DRAFT; run a new test. The credential value is never displayed."
    )


@admin_dp.message(Command("provider-test"))
async def admin_provider_test(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Format: /provider-test CODE sandbox|production")
        return
    _, code, environment = parts
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            provider = await session.scalar(
                select(IntegrationProvider).where(
                    IntegrationProvider.provider_code == code.lower(),
                    IntegrationProvider.environment == environment,
                )
            )
            if provider is None:
                raise ProviderError("Provider was not found.")
            user = await _authorized_admin(session, message.from_user.id, "system.configure")
            if user is None:
                raise ProviderError("Only an authorized Super Admin can run provider tests.")
            run = await test_provider_connection(
                session, provider_code=code, environment=environment, executed_by=user
            )
    except ProviderError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        f"Provider test {run.status.upper()}. Test ID: {run.id}. "
        + (
            (
                "Sandbox test invoice created; no real payment was made."
                if run.status == "passed"
                else "Sandbox test failed; no real payment was made."
            )
            if environment == "sandbox"
            else "Production test used read-only status and currency endpoints; no invoice or payment was created."
        )
    )


@admin_dp.message(Command("provider-activate"))
async def admin_provider_activate(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Format: /provider-activate CODE sandbox|production")
        return
    _, code, environment = parts
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            provider = await session.scalar(
                select(IntegrationProvider).where(
                    IntegrationProvider.provider_code == code.lower(),
                    IntegrationProvider.environment == environment,
                )
            )
            if provider is None:
                raise ProviderError("Provider was not found.")
            user = await _authorized_admin(
                session, message.from_user.id, _provider_permission(provider.category)
            )
            if user is None:
                raise ProviderError("Access denied or authentication required.")
            request = await create_approval_request(
                session,
                requester=user,
                action_code="provider.activate",
                resource_type="integration_provider",
                resource_id=f"{provider.provider_code}:{provider.environment}",
                payload={"provider_id": str(provider.id)},
            )
    except (ProviderError, ApprovalError) as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        f"Provider activation requested for {code} ({environment}).\n"
        f"Approval ID: <code>{request.id}</code>\n"
        "Two independent administrators must approve. Super Admin executes after approval.",
        parse_mode="HTML",
    )



@admin_dp.message(Command("provider-disable"))
async def admin_provider_disable(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Format: /provider-disable CODE sandbox|production")
        return
    _, code, environment = parts
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            user = await _authorized_admin(session, message.from_user.id, "system.configure")
            if user is None:
                raise ProviderError("Only Super Admin can disable provider connections.")
            provider = await disable_provider(
                session,
                provider_code=code,
                environment=environment,
                disabled_by=user,
            )
    except ProviderError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        f"Provider {provider.provider_code} ({environment}) disabled. "
        "New checkout requests using this provider are blocked."
    )



@admin_dp.message(Command("provider-history"))
async def admin_provider_history(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Format: /provider-history CODE sandbox|production")
        return
    _, code, environment = parts
    factory = get_session_factory()
    try:
        async with factory() as session:
            provider = await session.scalar(
                select(IntegrationProvider).where(
                    IntegrationProvider.provider_code == code.lower(),
                    IntegrationProvider.environment == environment,
                )
            )
            if provider is None:
                raise ProviderError("Provider was not found.")
            user = await _authorized_admin(session, message.from_user.id, "system.read")
            if user is None:
                raise ProviderError("Access denied or authentication required.")
            versions = await get_provider_config_history(
                session, provider_code=code, environment=environment, limit=10
            )
    except ProviderError as exc:
        await message.answer(str(exc))
        return
    rows = [
        f"v{item.version} · {item.change_type} · {item.created_at.isoformat()} · keys: {', '.join(sorted(item.config))}"
        for item in versions
    ]
    await message.answer(
        f"CONFIG HISTORY · {code} ({environment})\n"
        + ("\n".join(rows) if rows else "No configuration history.")
    )


@admin_dp.message(Command("provider-rollback"))
async def admin_provider_rollback(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=3)
    if len(parts) != 4:
        await message.answer("Format: /provider-rollback CODE sandbox|production VERSION")
        return
    _, code, environment, version_text = parts
    try:
        target_version = int(version_text)
        if target_version < 1:
            raise ValueError
    except ValueError:
        await message.answer("Configuration version must be a positive integer.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            provider = await session.scalar(
                select(IntegrationProvider).where(
                    IntegrationProvider.provider_code == code.lower(),
                    IntegrationProvider.environment == environment,
                )
            )
            if provider is None:
                raise ProviderError("Provider was not found.")
            user = await _authorized_admin(
                session, message.from_user.id, _provider_permission(provider.category)
            )
            if user is None:
                raise ProviderError("Access denied or authentication required.")
            request = await create_approval_request(
                session,
                requester=user,
                action_code="provider.rollback",
                resource_type="integration_provider",
                resource_id=f"{provider.provider_code}:{provider.environment}",
                payload={"provider_id": str(provider.id), "target_version": target_version},
            )
    except (ProviderError, ApprovalError) as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        f"Rollback to configuration v{target_version} requested.\n"
        f"Approval ID: <code>{request.id}</code>\n"
        "Two independent approvals are required. Execution restores configuration only (not credential values), creates a new version and resets the provider to DRAFT.",
        parse_mode="HTML",
    )



@admin_dp.message(Command("ledger-reconcile-order"))
async def admin_reconcile_order_ledger(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /ledger-reconcile-order ORDER_UUID")
        return
    try:
        order_id = UUID(parts[1])
    except ValueError:
        await message.answer("Order ID must be a valid UUID.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session:
            user = await _authorized_admin(session, message.from_user.id, "finance.manage")
            if user is None:
                raise ValueError("Finance permission and an active administrator session are required.")
            result = await reconcile_digital_delivery_ledger(session, order_id=order_id)
    except ValueError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        f"Ledger reconciliation completed.\nOrder status: {result['order_status']}\n"
        f"Journal: <code>{result['ledger_transaction_id']}</code>",
        parse_mode="HTML",
    )



@admin_dp.message(Command("support-queue"))
async def admin_support_queue(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    factory = get_session_factory()
    async with factory() as session:
        user = await _authorized_admin(session, message.from_user.id, "support.read")
        if user is None:
            await message.answer("Access denied or authentication required.")
            return
        tickets = await list_support_tickets(session, limit=20)
    if not tickets:
        await message.answer("SUPPORT QUEUE\nNo open tickets.")
        return
    lines = [
        f"{ticket.id} · {ticket.status.upper()} · {ticket.priority.upper()} · "
        f"customer {ticket.telegram_id} · {ticket.subject[:90]}"
        for ticket in tickets
    ]
    await message.answer(("SUPPORT QUEUE\n" + "\n".join(lines))[:3900])


@admin_dp.message(Command("support-ticket"))
async def admin_support_ticket(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /support-ticket TICKET_UUID")
        return
    try:
        ticket_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid ticket UUID.")
        return
    factory = get_session_factory()
    async with factory() as session:
        user = await _authorized_admin(session, message.from_user.id, "support.read")
        if user is None:
            await message.answer("Access denied or authentication required.")
            return
        result = await get_support_ticket(session, ticket_id=ticket_id)
    if result is None:
        await message.answer("Ticket was not found.")
        return
    ticket, messages = result
    lines = [
        f"{item.created_at:%Y-%m-%d %H:%M UTC} · {item.sender_type}: {item.body[:1000]}"
        for item in messages
    ]
    response = (
        f"Ticket: {ticket.id}\nStatus: {ticket.status}\nPriority: {ticket.priority}\n"
        f"Customer: {ticket.telegram_id}\nSubject: {ticket.subject}\n\n"
        + ("\n".join(lines) if lines else "No messages.")
    )
    await message.answer(response[:3900])


@admin_dp.message(Command("support-reply"))
async def admin_support_reply(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Format: /support-reply TICKET_UUID MESSAGE")
        return
    try:
        ticket_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid ticket UUID.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            user = await _authorized_admin(session, message.from_user.id, "support.manage")
            if user is None:
                raise SupportError("Access denied or authentication required.")
            ticket, support_message = await add_admin_ticket_message(
                session, ticket_id=ticket_id, admin_user_id=user.id, body=parts[2]
            )
            session.add(AdminAuditLog(
                actor_id=user.id,
                action_code="support.ticket.replied",
                resource_type="support_ticket",
                resource_id=str(ticket.id),
                event_metadata={"message_id": str(support_message.id)},
            ))
    except SupportError as exc:
        await message.answer(str(exc))
        return
    try:
        async with factory() as session:
            delivery = await deliver_telegram_notification(
                session,
                recipient_telegram_id=ticket.telegram_id,
                message=f"GR000KdZ Support · Ticket {ticket.id}\n\n{parts[2]}",
                idempotency_key=f"support-ticket:{ticket.id}:message:{support_message.id}",
            )
    except ValueError as exc:
        await message.answer(
            f"Reply saved to ticket {ticket.id}, but Telegram delivery was not attempted: {exc}"
        )
        return
    await message.answer(
        f"Reply saved. Notification delivery status: {delivery.status.upper()}."
        + (" No automatic retry will occur for an unknown delivery outcome." if delivery.status == "unknown" else "")
    )


@admin_dp.message(Command("support-close"))
async def admin_support_close(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /support-close TICKET_UUID")
        return
    try:
        ticket_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid ticket UUID.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            user = await _authorized_admin(session, message.from_user.id, "support.manage")
            if user is None:
                raise SupportError("Access denied or authentication required.")
            ticket = await set_ticket_status(session, ticket_id=ticket_id, status="closed")
            session.add(AdminAuditLog(
                actor_id=user.id,
                action_code="support.ticket.closed",
                resource_type="support_ticket",
                resource_id=str(ticket.id),
                event_metadata={},
            ))
    except SupportError as exc:
        await message.answer(str(exc))
        return
    await message.answer(f"Ticket {ticket.id} closed.")


@admin_dp.message(Command("support-assign"))
async def admin_support_assign(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Format: /support-assign TICKET_UUID ADMIN_TELEGRAM_ID")
        return
    try:
        ticket_id = UUID(parts[1])
        target_telegram_id = int(parts[2])
        if target_telegram_id <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Invalid ticket UUID or administrator Telegram ID.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            actor = await _authorized_admin(session, message.from_user.id, "support.manage")
            if actor is None:
                raise SupportError("Access denied or authentication required.")
            target = await session.scalar(
                select(AdminUser).where(
                    AdminUser.telegram_user_id == target_telegram_id,
                    AdminUser.status == "active",
                )
            )
            ticket = await session.scalar(
                select(SupportTicket).where(SupportTicket.id == ticket_id).with_for_update()
            )
            if target is None or ticket is None:
                raise SupportError("Active administrator or support ticket was not found.")
            if not await has_admin_permission(session, target.id, "support.manage"):
                raise SupportError("The selected administrator does not have support.manage permission.")
            ticket.assigned_admin_id = target.id
            ticket.updated_at = datetime.now(UTC)
            session.add(AdminAuditLog(
                actor_id=actor.id,
                action_code="support.ticket.assigned",
                resource_type="support_ticket",
                resource_id=str(ticket.id),
                event_metadata={"assigned_admin_id": str(target.id)},
            ))
    except SupportError as exc:
        await message.answer(str(exc))
        return
    await message.answer(f"Ticket {ticket_id} assigned to administrator {target_telegram_id}.")


@admin_dp.message(Command("support-priority"))
async def admin_support_priority(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Format: /support-priority TICKET_UUID low|normal|high|urgent")
        return
    try:
        ticket_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid ticket UUID.")
        return
    priority = parts[2].lower()
    if priority not in {"low", "normal", "high", "urgent"}:
        await message.answer("Priority must be low, normal, high, or urgent.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            actor = await _authorized_admin(session, message.from_user.id, "support.manage")
            if actor is None:
                raise SupportError("Access denied or authentication required.")
            ticket = await session.scalar(
                select(SupportTicket).where(SupportTicket.id == ticket_id).with_for_update()
            )
            if ticket is None:
                raise SupportError("Ticket was not found.")
            ticket.priority = priority
            ticket.updated_at = datetime.now(UTC)
            session.add(AdminAuditLog(
                actor_id=actor.id,
                action_code="support.ticket.priority_changed",
                resource_type="support_ticket",
                resource_id=str(ticket.id),
                event_metadata={"priority": priority},
            ))
    except SupportError as exc:
        await message.answer(str(exc))
        return
    await message.answer(f"Ticket {ticket_id} priority set to {priority}.")


@admin_dp.message(Command("notifications"))
async def admin_notifications(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    status_filter = parts[1].strip().lower() if len(parts) == 2 else None
    if status_filter and status_filter not in {"pending", "sent", "failed", "unknown"}:
        await message.answer("Status must be pending, sent, failed, or unknown.")
        return
    factory = get_session_factory()
    async with factory() as session:
        if await _authorized_admin(session, message.from_user.id, "notifications.read") is None:
            await message.answer("Access denied or authentication required.")
            return
        stmt = select(NotificationDelivery).order_by(desc(NotificationDelivery.created_at)).limit(20)
        if status_filter:
            stmt = stmt.where(NotificationDelivery.status == status_filter)
        rows = (await session.scalars(stmt)).all()
    if not rows:
        await message.answer("NOTIFICATION CENTER\nNo matching notification deliveries recorded.")
        return
    lines = [
        f"{item.id} · {item.status.upper()} · to {item.recipient_telegram_id} · "
        f"attempts {item.attempt_count} · {item.error_code or 'no error'}"
        for item in rows
    ]
    await message.answer(("NOTIFICATION CENTER\n" + "\n".join(lines)
                          + "\nUse /notification UUID for details. Unknown outcomes are never retried automatically.")[:3900])



@admin_dp.message(Command("products"))
async def admin_products(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    status_filter = parts[1].strip().lower() if len(parts) == 2 else None
    if status_filter and status_filter not in {"draft", "review", "published", "archived"}:
        await message.answer("Status must be draft, review, published, or archived.")
        return
    factory = get_session_factory()
    async with factory() as session:
        if await _authorized_admin(session, message.from_user.id, "products.read") is None:
            await message.answer("Access denied or authentication required.")
            return
        stmt = select(Product).order_by(desc(Product.created_at)).limit(25)
        if status_filter:
            stmt = stmt.where(Product.status == status_filter)
        rows = (await session.scalars(stmt)).all()
    lines = [
        f"{p.sku} · {p.status.upper()} · {p.product_type} · USD {p.base_price_minor / 100:.2f} · {p.title[:60]}"
        for p in rows
    ]
    await message.answer(("PRODUCT CATALOG\n" + ("\n".join(lines) or "No matching products."))[:3900])


@admin_dp.message(Command("product-create"))
async def admin_product_create(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=4)
    if len(parts) != 5:
        await message.answer("Format: /product-create SKU TYPE PRICE_MINOR TITLE")
        return
    _, sku, kind, raw_price, title = parts
    sku, kind, title = sku.strip().upper(), kind.strip().lower(), title.strip()
    try:
        price = int(raw_price)
        if price < 0 or price > 9_223_372_036_854_775_807:
            raise ValueError
    except ValueError:
        await message.answer("PRICE_MINOR must be a non-negative USD minor-unit integer.")
        return
    if not re.fullmatch(r"[A-Z0-9_-]{3,64}", sku) or kind not in PRODUCT_TYPES or not 2 <= len(title) <= 255:
        await message.answer("Invalid SKU, product type, or title.")
        return
    factory = get_session_factory()
    async with factory() as session, session.begin():
        actor = await _authorized_admin(session, message.from_user.id, "products.manage")
        if actor is None:
            await message.answer("Access denied or authentication required.")
            return
        if await session.scalar(select(Product.id).where(Product.sku == sku)):
            await message.answer("SKU already exists.")
            return
        product = Product(sku=sku, title=title, product_type=kind, status="draft",
                          base_price_minor=price, currency="USD", product_metadata={})
        session.add(product)
        session.add(AdminAuditLog(actor_id=actor.id, action_code="catalog.product.created",
                                  resource_type="product", resource_id=sku,
                                  event_metadata={"product_type": kind, "status": "draft"}))
    await message.answer(f"Product {sku} created as DRAFT; it is not visible to customers.")


@admin_dp.message(Command("product-update"))
async def admin_product_update(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=3)
    if len(parts) != 4:
        await message.answer("Format: /product-update SKU FIELD VALUE\nFields: title, description, price_minor, type, status")
        return
    _, sku, field, value = parts
    field = field.lower()
    if field not in {"title", "description", "price_minor", "type", "status"}:
        await message.answer("Unsupported product field.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            actor = await _authorized_admin(session, message.from_user.id, "products.manage")
            if actor is None:
                await message.answer("Access denied or authentication required.")
                return
            product = await session.scalar(select(Product).where(Product.sku == sku.upper()).with_for_update())
            if product is None:
                await message.answer("Product not found.")
                return
            if field == "title":
                if not 2 <= len(value.strip()) <= 255:
                    raise ValueError("Title must contain 2–255 characters.")
                product.title = value.strip()
            elif field == "description":
                if len(value) > 4000:
                    raise ValueError("Description is limited to 4000 characters.")
                product.description = value
            elif field == "price_minor":
                amount = int(value)
                if amount < 0 or amount > 9_223_372_036_854_775_807:
                    raise ValueError("Price must be a non-negative USD minor-unit integer.")
                product.base_price_minor = amount
            elif field == "type":
                if value.lower() not in PRODUCT_TYPES:
                    raise ValueError("Unsupported product type.")
                product.product_type = value.lower()
            else:
                status = value.lower()
                if status not in {"draft", "review", "archived", "published"}:
                    raise ValueError("Status must be draft, review, archived, or published.")
                if status == "published":
                    reason = await product_publication_error(session, product)
                    if reason:
                        raise ValueError("Cannot publish: " + reason)
                product.status = status
            product.updated_at = datetime.now(UTC)
            session.add(AdminAuditLog(actor_id=actor.id, action_code="catalog.product.updated",
                                      resource_type="product", resource_id=str(product.id),
                                      event_metadata={"field": field}))
    except (ValueError, InvalidOperation) as exc:
        await message.answer(str(exc))
        return
    await message.answer(f"Product {sku.upper()} updated ({field}).")


@admin_dp.message(Command("product-publish"))
async def admin_product_publish(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /product-publish SKU")
        return
    sku = parts[1].strip().upper()
    factory = get_session_factory()
    async with factory() as session, session.begin():
        actor = await _authorized_admin(session, message.from_user.id, "products.manage")
        if actor is None:
            await message.answer("Access denied or authentication required.")
            return
        product = await session.scalar(select(Product).where(Product.sku == sku).with_for_update())
        if product is None:
            await message.answer("Product not found.")
            return
        reason = await product_publication_error(session, product)
        if reason:
            await message.answer("Publication blocked: " + reason)
            return
        product.status = "published"
        product.updated_at = datetime.now(UTC)
        session.add(AdminAuditLog(actor_id=actor.id, action_code="catalog.product.published",
                                  resource_type="product", resource_id=str(product.id),
                                  event_metadata={"sku": sku}))
    await message.answer(f"Product {sku} published after catalog validation.")


@admin_dp.message(Command("product-archive"))
async def admin_product_archive(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /product-archive SKU")
        return
    sku = parts[1].strip().upper()
    factory = get_session_factory()
    async with factory() as session, session.begin():
        actor = await _authorized_admin(session, message.from_user.id, "products.manage")
        if actor is None:
            await message.answer("Access denied or authentication required.")
            return
        product = await session.scalar(select(Product).where(Product.sku == sku).with_for_update())
        if product is None:
            await message.answer("Product not found.")
            return
        product.status = "archived"
        product.updated_at = datetime.now(UTC)
        session.add(AdminAuditLog(actor_id=actor.id, action_code="catalog.product.archived",
                                  resource_type="product", resource_id=str(product.id),
                                  event_metadata={"sku": sku}))
    await message.answer(f"Product {sku} archived; the record is retained for order history.")


@admin_dp.message(Command("suppliers"))
async def admin_suppliers(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    factory = get_session_factory()
    async with factory() as session:
        if await _authorized_admin(session, message.from_user.id, "suppliers.read") is None:
            await message.answer("Access denied or authentication required.")
            return
        rows = (await session.scalars(select(Supplier).order_by(Supplier.name.asc()).limit(40))).all()
        adapters = (await session.scalars(select(IntegrationProvider).where(
            IntegrationProvider.category == "supplier"
        ).order_by(IntegrationProvider.provider_code.asc()))).all()
    lines = [
        f"{s.supplier_code} · {'ACTIVE' if s.active else 'INACTIVE'} · "
        f"terms={'documented' if s.settlement_terms_documented else 'missing'} · {s.name[:50]}"
        for s in rows
    ]
    adapter_lines = [f"{p.provider_code}/{p.environment}: {p.status} ({p.adapter_code})" for p in adapters]
    await message.answer(("SUPPLIERS\n" + ("\n".join(lines) or "No supplier records.")
                          + "\n\nAPI ADAPTER REGISTRY\n"
                          + ("\n".join(adapter_lines) or "No supplier API adapter registered; dispatch remains disabled."))[:3900])


@admin_dp.message(Command("supplier-create"))
async def admin_supplier_create(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=3)
    if len(parts) != 4:
        await message.answer("Format: /supplier-create CODE NAME SETTLEMENT_TERMS_REFERENCE")
        return
    _, code, name, reference = parts
    code = code.strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{2,64}", code) or not 2 <= len(name.strip()) <= 255 or not 3 <= len(reference.strip()) <= 120:
        await message.answer("Invalid supplier code, name, or settlement reference.")
        return
    factory = get_session_factory()
    async with factory() as session, session.begin():
        actor = await _authorized_admin(session, message.from_user.id, "suppliers.manage")
        if actor is None:
            await message.answer("Access denied or authentication required.")
            return
        if await session.scalar(select(Supplier.id).where(Supplier.supplier_code == code)):
            await message.answer("Supplier code already exists.")
            return
        session.add(Supplier(supplier_code=code, name=name.strip(), active=False,
                             settlement_terms_documented=True,
                             supplier_metadata={"settlement_terms_reference": reference.strip()}))
        session.add(AdminAuditLog(actor_id=actor.id, action_code="supplier.created_inactive",
                                  resource_type="supplier", resource_id=code,
                                  event_metadata={"settlement_terms_reference": reference.strip()}))
    await message.answer(f"Supplier {code} created INACTIVE. No API dispatch was enabled.")


@admin_dp.message(Command("supplier-activate"))
async def admin_supplier_activate(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /supplier-activate CODE")
        return
    code = parts[1].strip().lower()
    factory = get_session_factory()
    async with factory() as session, session.begin():
        actor = await _authorized_admin(session, message.from_user.id, "suppliers.manage")
        if actor is None:
            await message.answer("Access denied or authentication required.")
            return
        supplier = await session.scalar(select(Supplier).where(Supplier.supplier_code == code).with_for_update())
        if supplier is None:
            await message.answer("Supplier not found.")
            return
        if not supplier.settlement_terms_documented or not (supplier.supplier_metadata or {}).get("settlement_terms_reference"):
            await message.answer("Activation blocked: documented settlement terms and evidence reference are required.")
            return
        supplier.active = True
        session.add(AdminAuditLog(actor_id=actor.id, action_code="supplier.activated",
                                  resource_type="supplier", resource_id=code,
                                  event_metadata={"api_dispatch_enabled": False}))
    await message.answer(f"Supplier {code} activated for offer administration; API dispatch remains disabled.")


@admin_dp.message(Command("supplier-deactivate"))
async def admin_supplier_deactivate(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Format: /supplier-deactivate CODE REASON")
        return
    _, code, reason = parts
    code, reason = code.strip().lower(), reason.strip()
    if not 3 <= len(reason) <= 200:
        await message.answer("A 3–200 character reason is required.")
        return
    factory = get_session_factory()
    async with factory() as session, session.begin():
        actor = await _authorized_admin(session, message.from_user.id, "suppliers.manage")
        if actor is None:
            await message.answer("Access denied or authentication required.")
            return
        supplier = await session.scalar(select(Supplier).where(Supplier.supplier_code == code).with_for_update())
        if supplier is None:
            await message.answer("Supplier not found.")
            return
        supplier.active = False
        result = await session.execute(update(SupplierOffer).where(
            SupplierOffer.supplier_id == supplier.id, SupplierOffer.status == "verified"
        ).values(status="disabled"))
        session.add(AdminAuditLog(actor_id=actor.id, action_code="supplier.deactivated",
                                  resource_type="supplier", resource_id=code,
                                  event_metadata={"reason": reason, "disabled_verified_offers": result.rowcount or 0}))
    await message.answer(f"Supplier {code} deactivated; verified offers disabled.")


@admin_dp.message(Command("supplier-offers"))
async def admin_supplier_offers(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    code = parts[1].strip().lower() if len(parts) == 2 else None
    factory = get_session_factory()
    async with factory() as session:
        if await _authorized_admin(session, message.from_user.id, "suppliers.read") is None:
            await message.answer("Access denied or authentication required.")
            return
        stmt = select(SupplierOffer, Supplier).join(Supplier, Supplier.id == SupplierOffer.supplier_id)
        if code:
            stmt = stmt.where(Supplier.supplier_code == code)
        rows = (await session.execute(stmt.order_by(desc(SupplierOffer.created_at)).limit(30))).all()
    lines = [
        f"{offer.id} · {supplier.supplier_code}/{offer.supplier_offer_code} · {offer.status} · "
        f"USD {offer.supplier_cost_minor / 100:.2f} · {offer.availability_scope}"
        for offer, supplier in rows
    ]
    await message.answer(("SUPPLIER OFFERS\n" + ("\n".join(lines) or "No offers found."))[:3900])


@admin_dp.message(Command("supplier-offer-create"))
async def admin_supplier_offer_create(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=4)
    if len(parts) != 5:
        await message.answer("Format: /supplier-offer-create SUPPLIER_CODE PRODUCT_SKU OFFER_CODE COST_MINOR")
        return
    _, code, sku, offer_code, raw_cost = parts
    try:
        cost = int(raw_cost)
        if cost <= 0 or cost > 9_223_372_036_854_775_807:
            raise ValueError
    except ValueError:
        await message.answer("COST_MINOR must be a positive USD minor-unit integer.")
        return
    factory = get_session_factory()
    async with factory() as session, session.begin():
        actor = await _authorized_admin(session, message.from_user.id, "suppliers.manage")
        if actor is None:
            await message.answer("Access denied or authentication required.")
            return
        supplier = await session.scalar(select(Supplier).where(Supplier.supplier_code == code.lower()))
        product = await session.scalar(select(Product).where(Product.sku == sku.upper()))
        if supplier is None or product is None:
            await message.answer("Supplier or product not found.")
            return
        if not supplier.active or not supplier.settlement_terms_documented:
            await message.answer("Supplier must be active with documented settlement terms.")
            return
        if await session.scalar(select(SupplierOffer.id).where(
            SupplierOffer.supplier_id == supplier.id, SupplierOffer.supplier_offer_code == offer_code
        )):
            await message.answer("Offer code already exists for this supplier.")
            return
        offer = SupplierOffer(
            supplier_id=supplier.id, product_id=product.id, supplier_offer_code=offer_code,
            supplier_cost_minor=cost, shipping_cost_minor=0, mandatory_fees_minor=0,
            currency="USD", availability_scope="worldwide", available_countries=[],
            excluded_countries=[], status="draft",
        )
        session.add(offer)
        session.add(AdminAuditLog(actor_id=actor.id, action_code="supplier.offer.created_draft",
                                  resource_type="supplier_offer", resource_id=offer_code,
                                  event_metadata={"supplier_code": supplier.supplier_code, "product_sku": product.sku}))
    await message.answer(f"Offer {offer_code} created as DRAFT; no external dispatch is enabled.")


@admin_dp.message(Command("supplier-offer-verify"))
async def admin_supplier_offer_verify(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Format: /supplier-offer-verify OFFER_UUID EVIDENCE_REFERENCE")
        return
    try:
        offer_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid offer UUID.")
        return
    reference = parts[2].strip()
    if not 3 <= len(reference) <= 128:
        await message.answer("Evidence reference must contain 3–128 characters.")
        return
    factory = get_session_factory()
    async with factory() as session, session.begin():
        actor = await _authorized_admin(session, message.from_user.id, "suppliers.manage")
        if actor is None:
            await message.answer("Access denied or authentication required.")
            return
        offer = await session.scalar(select(SupplierOffer).where(SupplierOffer.id == offer_id).with_for_update())
        supplier = await session.get(Supplier, offer.supplier_id) if offer else None
        if offer is None or supplier is None:
            await message.answer("Offer or supplier not found.")
            return
        if not supplier.active or not supplier.settlement_terms_documented:
            await message.answer("Supplier is not active under documented terms.")
            return
        if offer.status == "disabled" or (offer.expires_at and offer.expires_at <= datetime.now(UTC)):
            await message.answer("Disabled or expired offers cannot be verified.")
            return
        offer.status = "verified"
        offer.verification_reference = reference
        offer.verified_at = datetime.now(UTC)
        session.add(AdminAuditLog(actor_id=actor.id, action_code="supplier.offer.verified",
                                  resource_type="supplier_offer", resource_id=str(offer.id),
                                  event_metadata={"verification_reference": reference}))
    await message.answer(f"Offer {offer_id} verified. Product price and destination checks remain separate.")


@admin_dp.message(Command("supplier-offer-disable"))
async def admin_supplier_offer_disable(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Format: /supplier-offer-disable OFFER_UUID REASON")
        return
    try:
        offer_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid offer UUID.")
        return
    reason = parts[2].strip()
    if not 3 <= len(reason) <= 200:
        await message.answer("Reason must contain 3–200 characters.")
        return
    factory = get_session_factory()
    async with factory() as session, session.begin():
        actor = await _authorized_admin(session, message.from_user.id, "suppliers.manage")
        if actor is None:
            await message.answer("Access denied or authentication required.")
            return
        offer = await session.scalar(select(SupplierOffer).where(SupplierOffer.id == offer_id).with_for_update())
        if offer is None:
            await message.answer("Offer not found.")
            return
        offer.status = "disabled"
        session.add(AdminAuditLog(actor_id=actor.id, action_code="supplier.offer.disabled",
                                  resource_type="supplier_offer", resource_id=str(offer.id),
                                  event_metadata={"reason": reason}))
    await message.answer(f"Offer {offer_id} disabled.")


@admin_dp.message(Command("orders"))
async def admin_orders(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    status_filter = parts[1].strip().upper() if len(parts) == 2 else None
    statuses = {"CREATED", "PRICE_VALIDATED", "PAYMENT_PENDING", "PAYMENT_CONFIRMED",
                "DIGITAL_DELIVERY_PENDING", "SUPPLIER_SUBMITTED", "PROCESSING",
                "COMPLETED", "FAILED", "REFUND_PENDING", "REFUNDED"}
    if status_filter and status_filter not in statuses:
        await message.answer("Unknown Order Guardian status.")
        return
    factory = get_session_factory()
    async with factory() as session:
        if await _authorized_admin(session, message.from_user.id, "orders.read") is None:
            await message.answer("Access denied or authentication required.")
            return
        stmt = select(Order).order_by(desc(Order.created_at)).limit(25)
        if status_filter:
            stmt = stmt.where(Order.status == status_filter)
        rows = (await session.scalars(stmt)).all()
    lines = [
        f"{o.id} · {o.status} · payment={o.payment_status} · {o.product_sku} · "
        f"{o.amount_minor / 100:.2f} {o.currency} · tg:{o.telegram_id or 'n/a'}"
        for o in rows
    ]
    await message.answer(("ORDER GUARDIAN\n" + ("\n".join(lines) or "No matching orders."))[:3900])


@admin_dp.message(Command("order"))
async def admin_order_detail(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /order ORDER_UUID")
        return
    try:
        order_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid order UUID.")
        return
    factory = get_session_factory()
    async with factory() as session:
        if await _authorized_admin(session, message.from_user.id, "orders.read") is None:
            await message.answer("Access denied or authentication required.")
            return
        order = await session.get(Order, order_id)
        if order is None:
            await message.answer("Order not found.")
            return
        delivery = await session.scalar(select(DigitalDeliveryOutbox).where(DigitalDeliveryOutbox.order_id == order.id))
        metadata = order.order_metadata if isinstance(order.order_metadata, dict) else {}
        safe_metadata = {k: v for k, v in metadata.items()
                         if not any(x in k.lower() for x in ("token", "secret", "password", "key", "credential"))}
    await message.answer(
        f"ORDER {order.id}\nSKU: {order.product_sku}\nCustomer: {order.telegram_id or 'n/a'}\n"
        f"Status: {order.status}\nPayment: {order.payment_status}\nAmount: {order.amount_minor / 100:.2f} {order.currency}\n"
        f"Supplier: {order.supplier_id or 'not assigned'}\nDelivery: {delivery.status if delivery else 'not created'}\n"
        f"Created: {order.created_at.isoformat() if order.created_at else 'n/a'}\n"
        f"Metadata: {json.dumps(safe_metadata, ensure_ascii=False)[:900]}"
    )


@admin_dp.message(Command("order-fail"))
async def admin_order_fail(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Format: /order-fail ORDER_UUID REASON\nOnly unpaid orders before fulfillment may be failed.")
        return
    try:
        order_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid order UUID.")
        return
    reason = parts[2].strip()
    if not 3 <= len(reason) <= 300:
        await message.answer("Reason must contain 3–300 characters.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            actor = await _authorized_admin(session, message.from_user.id, "orders.manage")
            if actor is None:
                await message.answer("Access denied or authentication required.")
                return
            order = await session.scalar(select(Order).where(Order.id == order_id).with_for_update())
            if order is None:
                await message.answer("Order not found.")
                return
            if order.payment_status != "unpaid" or order.supplier_id is not None:
                await message.answer("Blocked: order is not unpaid or already has a supplier assignment.")
                return
            delivery = await session.scalar(select(DigitalDeliveryOutbox).where(DigitalDeliveryOutbox.order_id == order.id))
            if delivery is not None and delivery.status in {"sending", "sent"}:
                await message.answer("Blocked: delivery has started or completed.")
                return
            previous = order.status
            target = validate_order_transition(previous, "FAILED")
            order.status = target.value
            order.updated_at = datetime.now(UTC)
            session.add(AuditEvent(actor_id=f"admin:{actor.id}", action="order.state.transitioned",
                                   resource_type="order", resource_id=str(order.id),
                                   event_metadata={"from_status": previous, "to_status": target.value,
                                                   "evidence": "admin_cancelled_unpaid_before_fulfillment",
                                                   "reason": reason}))
            session.add(AdminAuditLog(actor_id=actor.id, action_code="order.unpaid_cancelled",
                                      resource_type="order", resource_id=str(order.id),
                                      event_metadata={"from_status": previous, "reason": reason}))
    except (InvalidOrderTransition, OrderTransitionAuthorizationError) as exc:
        await message.answer(f"Order Guardian blocked transition: {exc}")
        return
    await message.answer(f"Order {order_id} marked FAILED. No payment, refund, supplier, or delivery action was triggered.")


@admin_dp.message(Command("order-review"))
async def admin_order_review(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Format: /order-review ORDER_UUID NOTE")
        return
    try:
        order_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid order UUID.")
        return
    note = parts[2].strip()
    if not 3 <= len(note) <= 1000:
        await message.answer("Review note must contain 3–1000 characters.")
        return
    factory = get_session_factory()
    async with factory() as session, session.begin():
        actor = await _authorized_admin(session, message.from_user.id, "orders.manage")
        if actor is None:
            await message.answer("Access denied or authentication required.")
            return
        order = await session.scalar(select(Order).where(Order.id == order_id).with_for_update())
        if order is None:
            await message.answer("Order not found.")
            return
        metadata = dict(order.order_metadata or {})
        metadata["admin_review"] = {"note": note, "reviewed_at": datetime.now(UTC).isoformat(),
                                    "reviewed_by": str(actor.id)}
        order.order_metadata = metadata
        order.updated_at = datetime.now(UTC)
        session.add(AdminAuditLog(actor_id=actor.id, action_code="order.review_recorded",
                                  resource_type="order", resource_id=str(order.id),
                                  event_metadata={"note_length": len(note)}))
    await message.answer(f"Review note saved for order {order_id}.")


@admin_dp.message(Command("customers"))
async def admin_customers(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    query = parts[1].strip() if len(parts) == 2 else None
    factory = get_session_factory()
    async with factory() as session:
        if await _authorized_admin(session, message.from_user.id, "users.read") is None:
            await message.answer("Access denied or authentication required.")
            return
        stmt = select(TelegramUser).order_by(desc(TelegramUser.created_at)).limit(20)
        if query:
            stmt = stmt.where(TelegramUser.telegram_id == int(query)) if query.isdigit() else stmt.where(
                TelegramUser.username.ilike("%" + query.lstrip("@") + "%"))
        rows = (await session.scalars(stmt)).all()
    lines = [
        f"{u.telegram_id} · @{u.username or 'no_username'} · {u.account_status.upper()} · "
        f"VIP{u.vip_level} · agent={u.agent_status}"
        for u in rows
    ]
    await message.answer(("CUSTOMERS\n" + ("\n".join(lines) or "No customers found."))[:3900])


@admin_dp.message(Command("customer"))
async def admin_customer_detail(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Format: /customer TELEGRAM_ID")
        return
    telegram_id = int(parts[1])
    factory = get_session_factory()
    async with factory() as session:
        if await _authorized_admin(session, message.from_user.id, "users.read") is None:
            await message.answer("Access denied or authentication required.")
            return
        user = await session.get(TelegramUser, telegram_id)
        if user is None:
            await message.answer("Customer not found.")
            return
        orders = await session.scalar(select(func.count()).select_from(Order).where(Order.telegram_id == telegram_id)) or 0
        referrals = await session.scalar(select(func.count()).select_from(Referral).where(Referral.referrer_telegram_id == telegram_id)) or 0
        qualified = await session.scalar(select(func.count()).select_from(Referral).where(
            Referral.referrer_telegram_id == telegram_id, Referral.status == "qualified")) or 0
        points = await session.scalar(select(func.coalesce(func.sum(LoyaltyLedgerEntry.points_delta), 0)).where(
            LoyaltyLedgerEntry.telegram_id == telegram_id, LoyaltyLedgerEntry.status == "posted")) or 0
    await message.answer(
        f"CUSTOMER {telegram_id}\nUsername: @{user.username or 'not set'}\n"
        f"Account: {user.account_status.upper()}\n"
        f"Suspension reason: {user.suspension_reason or 'none'}\n"
        f"VIP: {user.vip_level} · expires {user.vip_expires_at.isoformat() if user.vip_expires_at else 'n/a'}\n"
        f"Agent status: {user.agent_status}\nOrders: {orders}\nReferrals: {referrals} ({qualified} qualified)\n"
        f"Posted loyalty points: {points}\nVIP and points are derived from qualified activity; manual overrides are disabled."
    )




@admin_dp.message(Command("customer-suspend"))
async def admin_customer_suspend(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3 or not parts[1].isdigit():
        await message.answer("Format: /customer-suspend TELEGRAM_ID REASON")
        return
    telegram_id, reason = int(parts[1]), parts[2].strip()
    if not 3 <= len(reason) <= 500:
        await message.answer("Suspension reason must contain 3–500 characters.")
        return
    factory = get_session_factory()
    async with factory() as session, session.begin():
        actor = await _authorized_admin(session, message.from_user.id, "users.manage")
        if actor is None:
            await message.answer("Access denied or authentication required.")
            return
        user = await session.scalar(
            select(TelegramUser).where(TelegramUser.telegram_id == telegram_id).with_for_update()
        )
        if user is None:
            await message.answer("Customer not found.")
            return
        if user.account_status == "suspended":
            await message.answer("Customer is already suspended.")
            return
        user.account_status = "suspended"
        user.suspended_at = datetime.now(UTC)
        user.suspended_by_admin_id = actor.id
        user.suspension_reason = reason
        session.add(AdminAuditLog(
            actor_id=actor.id, action_code="customer.account.suspended",
            resource_type="telegram_user", resource_id=str(telegram_id),
            event_metadata={"reason": reason},
        ))
    await message.answer(
        f"Customer {telegram_id} suspended. New orders, agent applications, and reward redemptions are blocked; support remains available."
    )


@admin_dp.message(Command("customer-unsuspend"))
async def admin_customer_unsuspend(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3 or not parts[1].isdigit():
        await message.answer("Format: /customer-unsuspend TELEGRAM_ID REVIEW_REASON")
        return
    telegram_id, reason = int(parts[1]), parts[2].strip()
    if not 3 <= len(reason) <= 500:
        await message.answer("Review reason must contain 3–500 characters.")
        return
    factory = get_session_factory()
    async with factory() as session, session.begin():
        actor = await _authorized_admin(session, message.from_user.id, "users.manage")
        if actor is None:
            await message.answer("Access denied or authentication required.")
            return
        user = await session.scalar(
            select(TelegramUser).where(TelegramUser.telegram_id == telegram_id).with_for_update()
        )
        if user is None:
            await message.answer("Customer not found.")
            return
        if user.account_status != "suspended":
            await message.answer("Customer is not suspended.")
            return
        previous_reason = user.suspension_reason
        user.account_status = "active"
        user.suspended_at = None
        user.suspended_by_admin_id = None
        user.suspension_reason = None
        session.add(AdminAuditLog(
            actor_id=actor.id, action_code="customer.account.reactivated",
            resource_type="telegram_user", resource_id=str(telegram_id),
            event_metadata={"review_reason": reason, "previous_reason": previous_reason},
        ))
    await message.answer(f"Customer {telegram_id} reactivated. New orders and eligible actions are available again.")


@admin_dp.message(Command("agents"))
async def admin_agents(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    factory = get_session_factory()
    async with factory() as session:
        if await _authorized_admin(session, message.from_user.id, "referrals.read") is None:
            await message.answer("Access denied or authentication required.")
            return
        rows = (await session.scalars(select(AgentApplication).order_by(desc(AgentApplication.created_at)).limit(30))).all()
    lines = [f"{a.telegram_id} · {a.status.upper()} · {a.created_at.isoformat() if a.created_at else 'n/a'} · {(a.application_note or '')[:90]}" for a in rows]
    await message.answer(("AGENT APPLICATIONS\n" + ("\n".join(lines) or "No agent applications."))[:3900])


@admin_dp.message(Command("agent-review"))
async def admin_agent_review(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3 or not parts[1].isdigit() or parts[2].lower() not in {"approve", "reject"}:
        await message.answer("Format: /agent-review TELEGRAM_ID approve|reject")
        return
    telegram_id, approved = int(parts[1]), parts[2].lower() == "approve"
    factory = get_session_factory()
    async with factory() as session, session.begin():
        actor = await _authorized_admin(session, message.from_user.id, "referrals.manage")
        if actor is None:
            await message.answer("Access denied or authentication required.")
            return
        application = await apply_agent_review(session, telegram_id=telegram_id, approved=approved)
        if application is None:
            await message.answer("Agent application or customer not found.")
            return
        session.add(AdminAuditLog(actor_id=actor.id, action_code="agent.application.reviewed",
                                  resource_type="agent_application", resource_id=str(application.id),
                                  event_metadata={"telegram_id": telegram_id, "decision": "approved" if approved else "rejected"}))
    await message.answer(f"Agent application for {telegram_id}: {'APPROVED' if approved else 'REJECTED'}.")


@admin_dp.message(Command("redemptions"))
async def admin_redemptions(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    factory = get_session_factory()
    async with factory() as session:
        if await _authorized_admin(session, message.from_user.id, "referrals.read") is None:
            await message.answer("Access denied or authentication required.")
            return
        rows = (await session.scalars(select(RewardRedemption).order_by(desc(RewardRedemption.created_at)).limit(30))).all()
    lines = [f"{r.id} · {r.status.upper()} · tg:{r.telegram_id} · {r.reward_type} · {r.points} pts · {r.amount_minor} {r.currency}" for r in rows]
    await message.answer(("REWARD REDEMPTIONS\n" + ("\n".join(lines) or "No redemptions."))[:3900])


@admin_dp.message(Command("redemption-review"))
async def admin_redemption_review(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3 or parts[2].lower() not in {"approve", "reject"}:
        await message.answer("Format: /redemption-review REDEMPTION_UUID approve|reject")
        return
    try:
        redemption_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid redemption UUID.")
        return
    approved = parts[2].lower() == "approve"
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            actor = await _authorized_admin(session, message.from_user.id, "referrals.manage")
            if actor is None:
                await message.answer("Access denied or authentication required.")
                return
            redemption = await review_redemption(session, redemption_id=redemption_id, approved=approved)
            if redemption is None:
                await message.answer("Redemption not found.")
                return
            session.add(AdminAuditLog(actor_id=actor.id, action_code="loyalty.redemption.reviewed",
                                      resource_type="reward_redemption", resource_id=str(redemption.id),
                                      event_metadata={"decision": "approved" if approved else "rejected",
                                                      "points": redemption.points}))
    except ValueError as exc:
        await message.answer(str(exc))
        return
    await message.answer(f"Redemption {redemption_id}: {'APPROVED' if approved else 'REJECTED'}.")


@admin_dp.message(Command("reports"))
async def admin_reports(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    factory = get_session_factory()
    async with factory() as session:
        if await _authorized_admin(session, message.from_user.id, "dashboard.read") is None:
            await message.answer("Access denied or authentication required.")
            return
        customers = await session.scalar(select(func.count()).select_from(TelegramUser)) or 0
        products = await session.scalar(select(func.count()).select_from(Product)) or 0
        suppliers = await session.scalar(select(func.count()).select_from(Supplier)) or 0
        orders = await session.scalar(select(func.count()).select_from(Order)) or 0
        pending_agents = await session.scalar(select(func.count()).select_from(AgentApplication).where(AgentApplication.status == "pending")) or 0
        open_tickets = await session.scalar(select(func.count()).select_from(SupportTicket).where(SupportTicket.status.in_(("open", "in_progress", "waiting_customer")))) or 0
        failed_notifications = await session.scalar(select(func.count()).select_from(NotificationDelivery).where(NotificationDelivery.status == "failed")) or 0
        unknown_notifications = await session.scalar(select(func.count()).select_from(NotificationDelivery).where(NotificationDelivery.status == "unknown")) or 0
        product_rows = (await session.execute(select(Product.status, func.count()).group_by(Product.status))).all()
        order_rows = (await session.execute(select(Order.status, func.count()).group_by(Order.status))).all()
        active_suppliers = await session.scalar(select(func.count()).select_from(Supplier).where(Supplier.active.is_(True))) or 0
    ps = ", ".join(f"{status}:{count}" for status, count in product_rows) or "none"
    os = ", ".join(f"{status}:{count}" for status, count in order_rows) or "none"
    await message.answer(
        "OPERATIONS REPORT\n"
        f"Customers: {customers}\nProducts: {products} ({ps})\nSuppliers: {suppliers} ({active_suppliers} active)\n"
        f"Orders: {orders} ({os})\nPending agent applications: {pending_agents}\nOpen support tickets: {open_tickets}\n"
        f"Failed notifications: {failed_notifications}\nUnknown notification outcomes: {unknown_notifications}\n"
        "Unknown notification outcomes are never retried automatically."
    )


@admin_dp.message(Command("finance-report"))
async def admin_finance_report(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    factory = get_session_factory()
    async with factory() as session:
        if await _authorized_admin(session, message.from_user.id, "finance.read") is None:
            await message.answer("Access denied or authentication required.")
            return
        rows = (await session.execute(
            select(LedgerEntry.currency, func.sum(LedgerEntry.debit_minor), func.sum(LedgerEntry.credit_minor))
            .group_by(LedgerEntry.currency).order_by(LedgerEntry.currency)
        )).all()
        accounts = (await session.execute(select(LedgerAccount.account_code, LedgerAccount.account_name)
                                          .order_by(LedgerAccount.account_code))).all()
    if not rows:
        await message.answer("FINANCE REPORT\nNo ledger entries. Revenue is not inferred from order totals.")
        return
    summary = "\n".join(
        f"{currency}: debit {int(debit or 0)} minor · credit {int(credit or 0)} minor · "
        f"balanced={int(debit or 0) == int(credit or 0)}"
        for currency, debit, credit in rows
    )
    account_lines = "\n".join(f"{code}: {name}" for code, name in accounts[:20])
    await message.answer(("DOUBLE-ENTRY LEDGER REPORT\n" + summary + "\n\nAccounts:\n" + account_lines)[:3900])


@admin_dp.message(Command("notification"))
async def admin_notification_detail(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /notification NOTIFICATION_UUID")
        return
    try:
        notification_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid notification UUID.")
        return
    factory = get_session_factory()
    async with factory() as session:
        if await _authorized_admin(session, message.from_user.id, "notifications.read") is None:
            await message.answer("Access denied or authentication required.")
            return
        item = await session.get(NotificationDelivery, notification_id)
        if item is None:
            await message.answer("Notification not found.")
            return
    await message.answer(
        f"NOTIFICATION {item.id}\nStatus: {item.status}\nRecipient: {item.recipient_telegram_id}\n"
        f"Attempts: {item.attempt_count}\nLast attempt: {item.last_attempt_at.isoformat() if item.last_attempt_at else 'n/a'}\n"
        f"Sent: {item.sent_at.isoformat() if item.sent_at else 'n/a'}\nError: {item.error_code or 'none'}\n"
        f"Message:\n{item.message[:1000]}"
    )


@admin_dp.message(Command("admin-help"))
async def admin_help(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    factory = get_session_factory()
    async with factory() as session:
        actor = await _authorized_admin(session, message.from_user.id, "dashboard.read")
        if actor is None:
            await message.answer("Authentication required.")
            return
        groups = []
        if await has_admin_permission(session, actor.id, "products.read"):
            groups.append(
                "CATALOG\n/products [status]\n/product-create SKU TYPE PRICE_MINOR TITLE\n"
                "/product-update SKU FIELD VALUE\n/product-publish SKU\n/product-archive SKU"
            )
        if await has_admin_permission(session, actor.id, "suppliers.read"):
            groups.append(
                "SUPPLIERS\n/suppliers\n/supplier-offers [CODE]\n"
                "/supplier-create CODE NAME TERMS_REFERENCE\n/supplier-activate CODE\n"
                "/supplier-deactivate CODE REASON\n"
                "/supplier-offer-create CODE SKU OFFER_CODE COST_MINOR\n"
                "/supplier-offer-verify OFFER_UUID EVIDENCE_REFERENCE\n"
                "/supplier-offer-disable OFFER_UUID REASON"
            )
        if await has_admin_permission(session, actor.id, "orders.read"):
            groups.append(
                "ORDERS\n/orders [STATUS]\n/order ORDER_UUID\n/order-review ORDER_UUID NOTE\n"
                "/order-fail ORDER_UUID REASON"
            )
        if await has_admin_permission(session, actor.id, "users.read"):
            groups.append("CUSTOMERS\n/customers [TELEGRAM_ID_OR_USERNAME]\n/customer TELEGRAM_ID")
        if await has_admin_permission(session, actor.id, "users.manage"):
            groups.append("CUSTOMER CONTROLS\n/customer-suspend TELEGRAM_ID REASON\n/customer-unsuspend TELEGRAM_ID REVIEW_REASON")
        if await has_admin_permission(session, actor.id, "referrals.read"):
            groups.append(
                "AGENTS & REWARDS\n/agents\n/agent-review TELEGRAM_ID approve|reject\n"
                "/redemptions\n/redemption-review REDEMPTION_UUID approve|reject"
            )
        if await has_admin_permission(session, actor.id, "dashboard.read"):
            groups.append("REPORTS\n/reports")
        if await has_admin_permission(session, actor.id, "finance.read"):
            groups.append("FINANCE\n/finance-report")
        if await has_admin_permission(session, actor.id, "notifications.read"):
            groups.append("NOTIFICATIONS\n/notifications [status]\n/notification UUID")
        if await has_admin_permission(session, actor.id, "support.read"):
            groups.append(
                "SUPPORT\n/support-queue\n/support-ticket UUID\n/support-reply UUID MESSAGE\n"
                "/support-close UUID\n/support-assign UUID ADMIN_TELEGRAM_ID\n"
                "/support-priority UUID low|normal|high|urgent"
            )
    await message.answer(("GR000KdZ ADMIN COMMANDS\n\n" + "\n\n".join(groups))[:3900])
