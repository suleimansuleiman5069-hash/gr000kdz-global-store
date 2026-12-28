"""Referral qualification, immutable points ledger, VIP and redemption services."""
from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import (
    AgentApplication,
    AuditEvent,
    LoyaltyLedgerEntry,
    Order,
    Referral,
    RewardRedemption,
    TelegramUser,
)

VIP_THRESHOLDS = ((1, 200), (2, 350), (3, 500))
VIP_DURATION_DAYS = 60
POINTS_PER_NORMAL_REFERRAL = 1
POINTS_PER_AGENT_REFERRAL = 10


def _current_cycle_month() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


def _new_referral_code() -> str:
    return secrets.token_urlsafe(10).replace("-", "").replace("_", "")[:16].upper()


async def ensure_referral_code(session: AsyncSession, telegram_id: int) -> str:
    user = await session.scalar(
        select(TelegramUser).where(TelegramUser.telegram_id == telegram_id).with_for_update()
    )
    if user is None:
        raise ValueError("Telegram user must be initialized before referral code creation")
    if user.referral_code:
        return user.referral_code

    for _ in range(5):
        candidate = _new_referral_code()
        try:
            async with session.begin_nested():
                user.referral_code = candidate
                await session.flush()
            return candidate
        except IntegrityError:
            user.referral_code = None
    raise RuntimeError("Could not allocate a unique referral code")


async def register_referral(
    session: AsyncSession,
    *,
    referred_telegram_id: int,
    referral_code: str,
) -> bool:
    """Attach a new Telegram user to one referrer once; never overwrite attribution."""
    normalized = referral_code.strip().upper()
    if not normalized or len(normalized) > 24:
        return False
    referrer = await session.scalar(
        select(TelegramUser).where(TelegramUser.referral_code == normalized)
    )
    referred = await session.scalar(
        select(TelegramUser).where(TelegramUser.telegram_id == referred_telegram_id).with_for_update()
    )
    if (
        referrer is None
        or referred is None
        or referrer.telegram_id == referred_telegram_id
        or referred.referred_by_telegram_id is not None
    ):
        return False

    referral = Referral(
        id=uuid4(),
        referrer_telegram_id=referrer.telegram_id,
        referred_telegram_id=referred.telegram_id,
        referral_code=normalized,
    )
    try:
        async with session.begin_nested():
            referred.referred_by_telegram_id = referrer.telegram_id
            session.add(referral)
            await session.flush()
    except IntegrityError:
        return False
    session.add(AuditEvent(
        actor_id=f"telegram:{referred_telegram_id}",
        action="referral.registered",
        resource_type="referral",
        resource_id=str(referral.id),
        event_metadata={"referrer_telegram_id": referrer.telegram_id},
    ))
    return True


async def _qualify_referral_if_ready(
    session: AsyncSession,
    referral: Referral,
) -> bool:
    if (
        referral.status != "pending"
        or not referral.x_follow_verified
        or not referral.facebook_follow_verified
        or referral.first_purchase_order_id is None
    ):
        return False

    referrer = await session.scalar(
        select(TelegramUser)
        .where(TelegramUser.telegram_id == referral.referrer_telegram_id)
        .with_for_update()
    )
    if referrer is None:
        return False

    if referrer.agent_status in ("pending", "approved"):
        if referrer.agent_status != "approved" or not referral.first_purchase_is_wholesale:
            return False
        reward_points = POINTS_PER_AGENT_REFERRAL
        reward_type = "qualified_agent_referral"
    else:
        reward_points = POINTS_PER_NORMAL_REFERRAL
        reward_type = "qualified_customer_referral"

    referral.status = "qualified"
    referral.reward_points = reward_points
    referral.qualified_at = datetime.now(UTC)
    session.add(LoyaltyLedgerEntry(
        id=uuid4(),
        telegram_id=referral.referrer_telegram_id,
        points_delta=reward_points,
        cycle_month=_current_cycle_month(),
        entry_type=reward_type,
        status="posted",
        idempotency_key=f"referral:{referral.id}:reward",
        reference_type="referral",
        reference_id=str(referral.id),
        entry_metadata={"referred_telegram_id": referral.referred_telegram_id},
    ))

    qualified_count = await session.scalar(
        select(func.count(Referral.id)).where(
            Referral.referrer_telegram_id == referral.referrer_telegram_id,
            Referral.status == "qualified",
        )
    )
    vip_level = max(
        (level for level, threshold in VIP_THRESHOLDS if qualified_count >= threshold),
        default=0,
    )
    if vip_level > 0:
        referrer.vip_level = vip_level
        referrer.vip_expires_at = datetime.now(UTC) + timedelta(days=VIP_DURATION_DAYS)

    session.add(AuditEvent(
        actor_id="loyalty",
        action="referral.qualified",
        resource_type="referral",
        resource_id=str(referral.id),
        event_metadata={
            "reward_points": reward_points,
            "reward_type": reward_type,
            "qualified_referrals": qualified_count,
            "vip_level": vip_level,
        },
    ))
    return True


async def verify_referral_social(
    session: AsyncSession,
    *,
    referral_id: UUID,
    x_verified: bool,
    x_reference: str | None,
    facebook_verified: bool,
    facebook_reference: str | None,
) -> Referral | None:
    referral_snapshot = await session.scalar(
        select(Referral).where(Referral.id == referral_id)
    )
    if referral_snapshot is None:
        return None
    await session.scalar(
        select(TelegramUser)
        .where(TelegramUser.telegram_id == referral_snapshot.referrer_telegram_id)
        .with_for_update()
    )
    referral = await session.scalar(
        select(Referral).where(Referral.id == referral_id).with_for_update()
    )
    if referral is None:
        return None
    if referral.status != "pending":
        raise ValueError("Only pending referrals can be reviewed")
    if x_verified and not (x_reference and x_reference.strip()):
        raise ValueError("X verification requires an evidence reference")
    if facebook_verified and not (facebook_reference and facebook_reference.strip()):
        raise ValueError("Facebook verification requires an evidence reference")
    referral.x_follow_verified = x_verified
    referral.x_verification_reference = x_reference.strip()[:255] if x_reference else None
    referral.facebook_follow_verified = facebook_verified
    referral.facebook_verification_reference = (
        facebook_reference.strip()[:255] if facebook_reference else None
    )
    await _qualify_referral_if_ready(session, referral)
    session.add(AuditEvent(
        actor_id="admin",
        action="referral.social_verification_updated",
        resource_type="referral",
        resource_id=str(referral.id),
        event_metadata={
            "x_follow_verified": x_verified,
            "facebook_follow_verified": facebook_verified,
        },
    ))
    return referral


async def record_successful_purchase(
    session: AsyncSession,
    *,
    referred_telegram_id: int,
    order_id: UUID,
    wholesale: bool,
) -> bool:
    referral_snapshot = await session.scalar(
        select(Referral).where(Referral.referred_telegram_id == referred_telegram_id)
    )
    if referral_snapshot is None:
        return False
    await session.scalar(
        select(TelegramUser)
        .where(TelegramUser.telegram_id == referral_snapshot.referrer_telegram_id)
        .with_for_update()
    )
    referral = await session.scalar(
        select(Referral).where(Referral.id == referral_snapshot.id).with_for_update()
    )
    if referral is None or referral.status != "pending":
        return False
    if referral.first_purchase_order_id is None:
        referral.first_purchase_order_id = order_id
        referral.first_purchase_is_wholesale = wholesale
    elif wholesale and not referral.first_purchase_is_wholesale:
        referral.first_purchase_order_id = order_id
        referral.first_purchase_is_wholesale = True
    else:
        return False
    return await _qualify_referral_if_ready(session, referral)


async def apply_agent_review(
    session: AsyncSession,
    *,
    telegram_id: int,
    approved: bool,
) -> AgentApplication | None:
    user = await session.scalar(
        select(TelegramUser).where(TelegramUser.telegram_id == telegram_id).with_for_update()
    )
    application = await session.scalar(
        select(AgentApplication)
        .where(AgentApplication.telegram_id == telegram_id)
        .with_for_update()
    )
    if application is None or user is None:
        return None
    if approved and user.account_status == "suspended":
        raise ValueError("Suspended customers cannot be approved as agents.")
    now = datetime.now(UTC)
    application.status = "approved" if approved else "rejected"
    application.reviewed_at = now
    user.agent_status = application.status
    referrals = (await session.scalars(
        select(Referral)
        .where(
            Referral.referrer_telegram_id == telegram_id,
            Referral.status == "pending",
        )
        .with_for_update()
    )).all()
    for referral in referrals:
        await _qualify_referral_if_ready(session, referral)
    session.add(AuditEvent(
        actor_id="admin",
        action="agent.application_reviewed",
        resource_type="agent_application",
        resource_id=str(application.id),
        event_metadata={"telegram_id": telegram_id, "approved": approved},
    ))
    return application


async def submit_agent_application(
    session: AsyncSession,
    *,
    telegram_id: int,
    note: str | None = None,
) -> AgentApplication:
    user = await session.scalar(
        select(TelegramUser).where(TelegramUser.telegram_id == telegram_id).with_for_update()
    )
    if user is None:
        raise ValueError("Telegram user is not initialized")
    if user.account_status == "suspended":
        raise ValueError("This account is suspended. Contact support for a review.")
    existing = await session.scalar(
        select(AgentApplication).where(AgentApplication.telegram_id == telegram_id).with_for_update()
    )
    if existing is not None and existing.status in ("pending", "approved"):
        return existing
    if existing is None:
        existing = AgentApplication(
            id=uuid4(),
            telegram_id=telegram_id,
            application_note=note[:2000] if note else None,
            status="pending",
        )
        session.add(existing)
    else:
        existing.application_note = note[:2000] if note else None
        existing.status = "pending"
        existing.reviewed_at = None
    user.agent_status = "pending"
    session.add(AuditEvent(
        actor_id=f"telegram:{telegram_id}",
        action="agent.application_submitted",
        resource_type="agent_application",
        resource_id=str(existing.id),
        event_metadata={},
    ))
    return existing


async def loyalty_summary(session: AsyncSession, telegram_id: int) -> dict:
    user = await session.scalar(
        select(TelegramUser).where(TelegramUser.telegram_id == telegram_id).with_for_update()
    )
    if user is None:
        raise ValueError("Telegram user is not initialized")
    points = await session.scalar(
        select(func.coalesce(func.sum(LoyaltyLedgerEntry.points_delta), 0)).where(
            LoyaltyLedgerEntry.telegram_id == telegram_id,
            LoyaltyLedgerEntry.status == "posted",
            LoyaltyLedgerEntry.cycle_month == _current_cycle_month(),
        )
    )
    qualified = await session.scalar(
        select(func.count(Referral.id)).where(
            Referral.referrer_telegram_id == telegram_id,
            Referral.status == "qualified",
        )
    )
    pending = await session.scalar(
        select(func.count(Referral.id)).where(
            Referral.referrer_telegram_id == telegram_id,
            Referral.status == "pending",
        )
    )
    now = datetime.now(UTC)
    if user.vip_level and user.vip_expires_at and user.vip_expires_at <= now:
        expired_level = user.vip_level
        user.vip_level = 0
        user.vip_expires_at = None
        session.add(AuditEvent(
            actor_id="loyalty",
            action="vip.expired",
            resource_type="telegram_user",
            resource_id=str(telegram_id),
            event_metadata={"expired_level": expired_level},
        ))
    vip_active = bool(user.vip_level and user.vip_expires_at and user.vip_expires_at > now)
    return {
        "referral_code": await ensure_referral_code(session, telegram_id),
        "referral_link": f"https://t.me/GR000KDZ_GLOBAL_STORE_BOT?start=ref_{user.referral_code}",
        "points": int(points or 0),
        "qualified_referrals": int(qualified or 0),
        "pending_referrals": int(pending or 0),
        "vip_level": user.vip_level if vip_active else 0,
        "vip_expires_at": user.vip_expires_at.isoformat() if vip_active else None,
        "agent_status": user.agent_status,
    }


async def request_redemption(
    session: AsyncSession,
    *,
    telegram_id: int,
    reward_type: str,
    points: int,
    idempotency_key: str,
    order_id: UUID | None = None,
) -> RewardRedemption:
    if reward_type not in ("discount", "programming_credit", "usdt"):
        raise ValueError("Unsupported reward type")
    if points <= 0 or points > 1_000_000:
        raise ValueError("Invalid points amount")
    if not idempotency_key or len(idempotency_key) > 120:
        raise ValueError("Invalid redemption idempotency key")

    existing = await session.scalar(
        select(RewardRedemption).where(
            RewardRedemption.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        if (
            existing.telegram_id != telegram_id
            or existing.reward_type != reward_type
            or existing.points != points
            or existing.order_id != order_id
        ):
            raise ValueError("Redemption idempotency key conflict")
        return existing

    order = None
    if reward_type == "discount":
        if order_id is None:
            raise ValueError("Discount redemption requires an unpaid order")
        order = await session.scalar(
            select(Order).where(
                Order.id == order_id,
                Order.telegram_id == telegram_id,
            ).with_for_update()
        )
        if (
            order is None
            or order.payment_status not in ("unpaid", "pending")
            or (order.order_metadata or {}).get("invoice_creation_state") in ("creating", "unknown", "ready")
        ):
            raise ValueError("Order is not eligible for points discount")

    user = await session.scalar(
        select(TelegramUser).where(TelegramUser.telegram_id == telegram_id).with_for_update()
    )
    if user is None:
        raise ValueError("Telegram user is not initialized")
    if user.account_status == "suspended":
        raise ValueError("This account is suspended. Contact support for a review.")
    # Re-check after acquiring the user/order locks so concurrent retries return
    # the original redemption instead of consuming points twice or failing late.
    existing = await session.scalar(
        select(RewardRedemption)
        .where(RewardRedemption.idempotency_key == idempotency_key)
        .with_for_update()
    )
    if existing is not None:
        if (
            existing.telegram_id != telegram_id
            or existing.reward_type != reward_type
            or existing.points != points
            or existing.order_id != order_id
        ):
            raise ValueError("Redemption idempotency key conflict")
        return existing
    balance = int(await session.scalar(
        select(func.coalesce(func.sum(LoyaltyLedgerEntry.points_delta), 0)).where(
            LoyaltyLedgerEntry.telegram_id == telegram_id,
            LoyaltyLedgerEntry.status == "posted",
            LoyaltyLedgerEntry.cycle_month == _current_cycle_month(),
        )
    ) or 0)
    if points > balance:
        raise ValueError("Insufficient points")

    if reward_type == "discount":
        max_points = max(0, (order.amount_minor - 500) // 150)
        if points > max_points:
            raise ValueError("Discount would reduce the cash payment below $5")
        amount_minor = points * 150
        order.amount_minor -= amount_minor
        metadata = dict(order.order_metadata or {})
        metadata["loyalty_discount_minor"] = int(metadata.get("loyalty_discount_minor", 0)) + amount_minor
        metadata["loyalty_discount_points"] = int(metadata.get("loyalty_discount_points", 0)) + points
        order.order_metadata = metadata
        status = "approved"
        currency = "USD"
    elif reward_type == "programming_credit":
        amount_minor = points * 100
        status = "pending"
        currency = "USD"
    else:
        if points < 30:
            raise ValueError("USDT redemption requires at least 30 points")
        amount_minor = points * 90
        status = "pending"
        currency = "USDT"

    redemption = RewardRedemption(
        id=uuid4(),
        telegram_id=telegram_id,
        order_id=order_id,
        reward_type=reward_type,
        points=points,
        amount_minor=amount_minor,
        currency=currency,
        status=status,
        idempotency_key=idempotency_key,
        redemption_metadata={"manual_fulfillment_required": reward_type != "discount"},
    )
    session.add(redemption)
    session.add(LoyaltyLedgerEntry(
        id=uuid4(),
        telegram_id=telegram_id,
        points_delta=-points,
        cycle_month=_current_cycle_month(),
        entry_type="redemption_reserved",
        status="posted",
        idempotency_key=f"redemption:{idempotency_key}",
        reference_type="redemption",
        reference_id=str(redemption.id),
        entry_metadata={"reward_type": reward_type},
    ))
    session.add(AuditEvent(
        actor_id=f"telegram:{telegram_id}",
        action="loyalty.redemption_requested",
        resource_type="redemption",
        resource_id=str(redemption.id),
        event_metadata={
            "reward_type": reward_type,
            "points": points,
            "amount_minor": amount_minor,
            "currency": currency,
            "status": status,
        },
    ))
    return redemption


async def review_redemption(
    session: AsyncSession,
    *,
    redemption_id: UUID,
    approved: bool,
) -> RewardRedemption | None:
    redemption = await session.scalar(
        select(RewardRedemption).where(
            RewardRedemption.id == redemption_id
        ).with_for_update()
    )
    if redemption is None:
        return None
    if redemption.status != "pending":
        raise ValueError("Only pending redemptions can be reviewed")
    redemption.status = "approved" if approved else "rejected"
    redemption.reviewed_at = datetime.now(UTC)
    if not approved:
        reservation_cycle = await session.scalar(
            select(LoyaltyLedgerEntry.cycle_month)
            .where(
                LoyaltyLedgerEntry.reference_type == "redemption",
                LoyaltyLedgerEntry.reference_id == str(redemption.id),
                LoyaltyLedgerEntry.entry_type == "redemption_reserved",
                LoyaltyLedgerEntry.points_delta == -redemption.points,
                LoyaltyLedgerEntry.status == "posted",
            )
            .with_for_update()
        )
        if reservation_cycle is None:
            raise ValueError(
                "Redemption reservation ledger entry is missing; manual reconciliation is required"
            )
        session.add(LoyaltyLedgerEntry(
            id=uuid4(),
            telegram_id=redemption.telegram_id,
            points_delta=redemption.points,
            cycle_month=reservation_cycle,
            entry_type="redemption_released",
            status="posted",
            idempotency_key=f"redemption-release:{redemption.id}",
            reference_type="redemption",
            reference_id=str(redemption.id),
            entry_metadata={"reason": "redemption_rejected"},
        ))
    session.add(AuditEvent(
        actor_id="admin",
        action="loyalty.redemption_reviewed",
        resource_type="redemption",
        resource_id=str(redemption.id),
        event_metadata={"approved": approved},
    ))
    return redemption


async def fulfill_redemption(
    session: AsyncSession,
    *,
    redemption_id: UUID,
    fulfillment_reference: str,
) -> RewardRedemption | None:
    redemption = await session.scalar(
        select(RewardRedemption).where(
            RewardRedemption.id == redemption_id
        ).with_for_update()
    )
    if redemption is None:
        return None
    if redemption.status != "approved":
        raise ValueError("Only approved redemptions can be marked fulfilled")
    if not fulfillment_reference.strip():
        raise ValueError("A fulfillment reference is required")
    redemption.status = "fulfilled"
    redemption.reviewed_at = datetime.now(UTC)
    metadata = dict(redemption.redemption_metadata or {})
    metadata["fulfillment_reference"] = fulfillment_reference.strip()[:255]
    redemption.redemption_metadata = metadata
    session.add(AuditEvent(
        actor_id="admin",
        action="loyalty.redemption_fulfilled",
        resource_type="redemption",
        resource_id=str(redemption.id),
        event_metadata={"reward_type": redemption.reward_type},
    ))
    return redemption
