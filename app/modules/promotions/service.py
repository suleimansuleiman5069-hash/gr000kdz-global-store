"""Transactional promo validation, reservation and usage analytics."""
from __future__ import annotations

import re
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.promotions.models import PromoCampaign, PromoCode, PromoRedemption


class PromoCodeError(ValueError):
    """A promo code cannot be applied under its current rules."""


def normalize_promo_code(value: str) -> str:
    code = value.strip().upper()
    if not re.fullmatch(r"[A-Z0-9_-]{4,32}", code):
        raise PromoCodeError("Promo code must be 4–32 characters: A–Z, 0–9, underscore or hyphen.")
    return code


def effective_promo_status(code: PromoCode, *, now: datetime | None = None, used_count: int = 0) -> str:
    current = now or datetime.now(UTC)
    if code.status in {"draft", "paused", "expired"}:
        return code.status
    if code.expires_at <= current:
        return "expired"
    if code.starts_at > current:
        return "scheduled"
    if code.max_total_uses is not None and used_count >= code.max_total_uses:
        return "exhausted"
    return "active"


def calculate_discount_minor(
    code: PromoCode,
    *,
    order_amount_minor: int,
    currency: str,
    min_payable_minor: int = 1,
) -> int:
    if order_amount_minor <= 0:
        raise PromoCodeError("Order amount must be positive.")
    if currency.upper() != code.currency:
        raise PromoCodeError("Promo code currency does not match the order.")
    if order_amount_minor < code.min_order_minor:
        raise PromoCodeError("Order does not meet the promo minimum.")
    if min_payable_minor < 0 or min_payable_minor > order_amount_minor:
        raise PromoCodeError("Invalid minimum payable amount.")
    if code.discount_type == "percent":
        discount = (order_amount_minor * code.discount_value) // 10000
    elif code.discount_type == "fixed":
        discount = min(code.discount_value, order_amount_minor)
    else:
        raise PromoCodeError("Unsupported promo discount type.")
    if code.max_discount_minor is not None:
        discount = min(discount, code.max_discount_minor)
    discount = min(discount, order_amount_minor)
    if discount > order_amount_minor - min_payable_minor:
        raise PromoCodeError("Promo discount would violate the minimum payable or profit floor.")
    return discount


def validate_promo_scope(
    code: PromoCode,
    *,
    product_sku: str | None,
    country: str | None,
    customer_segment: str | None,
) -> None:
    scope = code.scope or {}
    product_skus = scope.get("product_skus") or []
    countries = scope.get("countries") or []
    segments = scope.get("customer_segments") or []
    if product_skus and product_sku not in product_skus:
        raise PromoCodeError("Promo code is not valid for this product.")
    if countries and (country or "").upper() not in countries:
        raise PromoCodeError("Promo code is not valid in this country.")
    if segments and customer_segment not in segments:
        raise PromoCodeError("Customer is not eligible for this promo code.")


async def create_promo_code(
    session: AsyncSession,
    *,
    code: str,
    discount_type: str,
    discount_value: int,
    starts_at: datetime,
    expires_at: datetime,
    created_by: UUID,
    max_total_uses: int | None = None,
    max_uses_per_user: int = 1,
    currency: str = "USD",
    min_order_minor: int = 0,
    max_discount_minor: int | None = None,
    scope: dict | None = None,
    campaign_id: UUID | None = None,
    activate: bool = False,
) -> PromoCode:
    normalized = normalize_promo_code(code)
    if discount_type not in {"percent", "fixed"}:
        raise PromoCodeError("Discount type must be percent or fixed.")
    if discount_type == "percent" and not 1 <= discount_value <= 10000:
        raise PromoCodeError("Percentage discount must be 0.01%–100.00%, expressed in basis points.")
    if discount_type == "fixed" and discount_value <= 0:
        raise PromoCodeError("Fixed discount must be positive minor units.")
    if starts_at >= expires_at:
        raise PromoCodeError("Promo expiry must be later than its start.")
    if max_total_uses is not None and max_total_uses < 1:
        raise PromoCodeError("Total usage limit must be positive.")
    if max_uses_per_user < 1 or min_order_minor < 0:
        raise PromoCodeError("Invalid per-user usage limit or minimum order.")
    if max_discount_minor is not None and max_discount_minor < 1:
        raise PromoCodeError("Maximum discount must be positive minor units.")
    if currency != "USD":
        raise PromoCodeError("Only USD promo codes are enabled until multi-currency pricing is verified.")
    if await session.scalar(select(PromoCode.id).where(PromoCode.code == normalized)):
        raise PromoCodeError("Promo code already exists.")
    if campaign_id is not None and not await session.scalar(
        select(PromoCampaign.id).where(PromoCampaign.id == campaign_id)
    ):
        raise PromoCodeError("Promo campaign does not exist.")
    record = PromoCode(
        code=normalized,
        campaign_id=campaign_id,
        discount_type=discount_type,
        discount_value=discount_value,
        currency=currency,
        min_order_minor=min_order_minor,
        max_discount_minor=max_discount_minor,
        max_total_uses=max_total_uses,
        max_uses_per_user=max_uses_per_user,
        starts_at=starts_at,
        expires_at=expires_at,
        status="active" if activate else "draft",
        scope=scope or {},
        created_by=created_by,
    )
    session.add(record)
    await session.flush()
    return record


async def get_promo_code_stats(session: AsyncSession, code_value: str) -> dict:
    normalized = normalize_promo_code(code_value)
    code = await session.scalar(select(PromoCode).where(PromoCode.code == normalized))
    if code is None:
        raise PromoCodeError("Promo code was not found.")
    used_filter = (
        PromoRedemption.promo_code_id == code.id,
        PromoRedemption.status == "consumed",
    )
    reserved_filter = (
        PromoRedemption.promo_code_id == code.id,
        PromoRedemption.status == "reserved",
    )
    used_count = await session.scalar(
        select(func.count()).select_from(PromoRedemption).where(*used_filter)
    ) or 0
    unique_users = await session.scalar(
        select(func.count(distinct(PromoRedemption.telegram_id))).where(*used_filter)
    ) or 0
    reserved_count = await session.scalar(
        select(func.count()).select_from(PromoRedemption).where(*reserved_filter)
    ) or 0
    total_discount = await session.scalar(
        select(func.coalesce(func.sum(PromoRedemption.discount_minor), 0)).where(*used_filter)
    ) or 0
    now = datetime.now(UTC)
    campaign_status = None
    if code.campaign_id:
        campaign = await session.get(PromoCampaign, code.campaign_id)
        if campaign:
            campaign_status = campaign.status
            if campaign.status != "active" and code.status == "active":
                status = "campaign_" + campaign.status
            else:
                status = effective_promo_status(code, now=now, used_count=used_count + reserved_count)
    else:
        status = effective_promo_status(code, now=now, used_count=used_count + reserved_count)
    remaining = None if code.max_total_uses is None else max(0, code.max_total_uses - used_count - reserved_count)
    seconds_to_expiry = max(0, int((code.expires_at - now).total_seconds()))
    return {
        "code": code.code,
        "status": status,
        "discount_type": code.discount_type,
        "discount_value": code.discount_value,
        "currency": code.currency,
        "total_uses": used_count,
        "unique_users": unique_users,
        "reserved_uses": reserved_count,
        "remaining_uses": remaining,
        "total_discount_minor": int(total_discount),
        "starts_at": code.starts_at,
        "expires_at": code.expires_at,
        "seconds_to_expiry": seconds_to_expiry,
        "max_total_uses": code.max_total_uses,
        "max_uses_per_user": code.max_uses_per_user,
        "campaign_status": campaign_status,
    }


async def reserve_promo_redemption(
    session: AsyncSession,
    *,
    code_value: str,
    order_id: UUID,
    telegram_id: int,
    idempotency_key: str,
    order_amount_minor: int,
    currency: str,
    min_payable_minor: int = 1,
    product_sku: str | None = None,
    country: str | None = None,
    customer_segment: str | None = None,
) -> PromoRedemption:
    normalized = normalize_promo_code(code_value)
    if not idempotency_key or len(idempotency_key) > 255:
        raise PromoCodeError("A valid idempotency key is required.")
    existing = await session.scalar(
        select(PromoRedemption).where(PromoRedemption.idempotency_key == idempotency_key)
    )
    if existing:
        if (
            existing.order_id == order_id
            and existing.telegram_id == telegram_id
            and existing.promo_code_id == (await session.scalar(select(PromoCode.id).where(PromoCode.code == normalized)))
        ):
            return existing
        raise PromoCodeError("Idempotency key was already used for a different redemption.")
    code = await session.scalar(
        select(PromoCode).where(PromoCode.code == normalized).with_for_update()
    )
    if code is None:
        raise PromoCodeError("Promo code was not found.")
    now = datetime.now(UTC)
    used_count = await session.scalar(
        select(func.count()).select_from(PromoRedemption).where(
            PromoRedemption.promo_code_id == code.id,
            PromoRedemption.status.in_(("reserved", "consumed")),
        )
    ) or 0
    status = effective_promo_status(code, now=now, used_count=used_count)
    if status != "active":
        raise PromoCodeError(f"Promo code is {status}.")
    if code.campaign_id:
        campaign = await session.get(PromoCampaign, code.campaign_id)
        if campaign is None or campaign.status != "active" or campaign.starts_at > now or campaign.ends_at <= now:
            raise PromoCodeError("Promo campaign is not active.")
    validate_promo_scope(
        code,
        product_sku=product_sku,
        country=country,
        customer_segment=customer_segment,
    )
    user_count = await session.scalar(
        select(func.count()).select_from(PromoRedemption).where(
            PromoRedemption.promo_code_id == code.id,
            PromoRedemption.telegram_id == telegram_id,
            PromoRedemption.status.in_(("reserved", "consumed")),
        )
    ) or 0
    if user_count >= code.max_uses_per_user:
        raise PromoCodeError("This customer has reached the promo usage limit.")
    discount_minor = calculate_discount_minor(
        code,
        order_amount_minor=order_amount_minor,
        currency=currency,
        min_payable_minor=min_payable_minor,
    )
    redemption = PromoRedemption(
        promo_code_id=code.id,
        order_id=order_id,
        telegram_id=telegram_id,
        idempotency_key=idempotency_key,
        status="reserved",
        discount_minor=discount_minor,
    )
    session.add(redemption)
    await session.flush()
    return redemption


async def transition_promo_redemption(
    session: AsyncSession, *, idempotency_key: str, target_status: str
) -> PromoRedemption:
    if target_status not in {"consumed", "released", "refunded"}:
        raise PromoCodeError("Invalid promo redemption transition.")
    redemption = await session.scalar(
        select(PromoRedemption).where(
            PromoRedemption.idempotency_key == idempotency_key
        ).with_for_update()
    )
    if redemption is None:
        raise PromoCodeError("Promo redemption was not found.")
    if redemption.status == target_status:
        return redemption
    allowed = {
        "reserved": {"consumed", "released"},
        "consumed": {"refunded"},
        "released": set(),
        "refunded": set(),
    }
    if target_status not in allowed.get(redemption.status, set()):
        raise PromoCodeError("Invalid promo redemption state transition.")
    redemption.status = target_status
    if target_status == "consumed":
        redemption.consumed_at = datetime.now(UTC)
    return redemption


async def set_promo_code_status(
    session: AsyncSession, *, code_value: str, status: str
) -> PromoCode:
    if status not in {"active", "paused", "expired"}:
        raise PromoCodeError("Invalid promo code status.")
    normalized = normalize_promo_code(code_value)
    code = await session.scalar(select(PromoCode).where(PromoCode.code == normalized).with_for_update())
    if code is None:
        raise PromoCodeError("Promo code was not found.")
    if status == "active":
        if code.expires_at <= datetime.now(UTC):
            raise PromoCodeError("Expired promo codes cannot be reactivated.")
        if code.max_total_uses is not None:
            used = await session.scalar(
                select(func.count()).select_from(PromoRedemption).where(
                    PromoRedemption.promo_code_id == code.id,
                    PromoRedemption.status.in_(("reserved", "consumed")),
                )
            ) or 0
            if used >= code.max_total_uses:
                raise PromoCodeError("Usage limit has already been reached.")
    code.status = status
    return code
