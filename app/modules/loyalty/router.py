"""Administrative review APIs for referral verification, agents and redemptions."""
from __future__ import annotations

from calendar import monthrange
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.models import (
    AgentApplication,
    AuditEvent,
    LoyaltyMonthlyNotice,
    Referral,
    RewardRedemption,
)
from app.core.security import require_admin
from app.modules.loyalty.notifications import (
    notify_monthly_points_expiry,
    retry_monthly_points_notice,
)
from app.modules.loyalty.service import (
    apply_agent_review,
    fulfill_redemption,
    review_redemption,
    verify_referral_social,
)

router = APIRouter(prefix="/loyalty", tags=["loyalty"])


class SocialVerificationRequest(BaseModel):
    x_verified: bool
    x_reference: str | None = Field(default=None, max_length=255)
    facebook_verified: bool
    facebook_reference: str | None = Field(default=None, max_length=255)


class AgentReviewRequest(BaseModel):
    approved: bool


class RedemptionReviewRequest(BaseModel):
    approved: bool


class RedemptionFulfillmentRequest(BaseModel):
    fulfillment_reference: str = Field(min_length=3, max_length=255)


class MonthlyNoticeRequeueRequest(BaseModel):
    reconciliation_reference: str = Field(min_length=8, max_length=255)
    delivery_confirmed_not_sent: bool = False


@router.get("/admin/referrals", dependencies=[Depends(require_admin)])
async def list_referrals(
    status: str = Query(default="pending", pattern="^(pending|qualified|rejected)$"),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    referrals = (await session.scalars(
        select(Referral)
        .where(Referral.status == status)
        .order_by(Referral.created_at.asc())
        .limit(100)
    )).all()
    return [
        {
            "id": str(item.id),
            "referrer_telegram_id": item.referrer_telegram_id,
            "referred_telegram_id": item.referred_telegram_id,
            "x_follow_verified": item.x_follow_verified,
            "facebook_follow_verified": item.facebook_follow_verified,
            "has_first_purchase": item.first_purchase_order_id is not None,
            "first_purchase_is_wholesale": item.first_purchase_is_wholesale,
            "status": item.status,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        }
        for item in referrals
    ]


@router.post("/admin/referrals/{referral_id}/verify", dependencies=[Depends(require_admin)])
async def verify_referral(
    referral_id: UUID,
    payload: SocialVerificationRequest,
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        referral = await verify_referral_social(
            session,
            referral_id=referral_id,
            x_verified=payload.x_verified,
            x_reference=payload.x_reference,
            facebook_verified=payload.facebook_verified,
            facebook_reference=payload.facebook_reference,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    if referral is None:
        raise HTTPException(status_code=404, detail="Referral not found")
    await session.commit()
    return {
        "id": str(referral.id),
        "status": referral.status,
        "reward_points": referral.reward_points,
    }


@router.get("/admin/agents", dependencies=[Depends(require_admin)])
async def list_agent_applications(
    status: str = Query(default="pending", pattern="^(pending|approved|rejected)$"),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    applications = (await session.scalars(
        select(AgentApplication)
        .where(AgentApplication.status == status)
        .order_by(AgentApplication.created_at.asc())
        .limit(100)
    )).all()
    return [
        {
            "id": str(item.id),
            "telegram_id": item.telegram_id,
            "note": item.application_note,
            "status": item.status,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        }
        for item in applications
    ]


@router.post("/admin/agents/{telegram_id}/review", dependencies=[Depends(require_admin)])
async def review_agent_application(
    telegram_id: int,
    payload: AgentReviewRequest,
    session: AsyncSession = Depends(get_session),
) -> dict:
    application = await apply_agent_review(
        session, telegram_id=telegram_id, approved=payload.approved
    )
    if application is None:
        raise HTTPException(status_code=404, detail="Agent application not found")
    await session.commit()
    return {"telegram_id": telegram_id, "status": application.status}


@router.get("/admin/redemptions", dependencies=[Depends(require_admin)])
async def list_redemptions(
    status: str = Query(default="pending", pattern="^(pending|approved|rejected|fulfilled|cancelled)$"),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    redemptions = (await session.scalars(
        select(RewardRedemption)
        .where(RewardRedemption.status == status)
        .order_by(RewardRedemption.created_at.asc())
        .limit(100)
    )).all()
    return [
        {
            "id": str(item.id),
            "telegram_id": item.telegram_id,
            "order_id": str(item.order_id) if item.order_id else None,
            "reward_type": item.reward_type,
            "points": item.points,
            "amount_minor": item.amount_minor,
            "currency": item.currency,
            "status": item.status,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        }
        for item in redemptions
    ]


@router.post("/admin/redemptions/{redemption_id}/review", dependencies=[Depends(require_admin)])
async def review_reward_redemption(
    redemption_id: UUID,
    payload: RedemptionReviewRequest,
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        redemption = await review_redemption(
            session, redemption_id=redemption_id, approved=payload.approved
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    if redemption is None:
        raise HTTPException(status_code=404, detail="Redemption not found")
    await session.commit()
    return {"id": str(redemption.id), "status": redemption.status}


@router.post("/admin/redemptions/{redemption_id}/fulfill", dependencies=[Depends(require_admin)])
async def fulfill_reward_redemption(
    redemption_id: UUID,
    payload: RedemptionFulfillmentRequest,
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        redemption = await fulfill_redemption(
            session,
            redemption_id=redemption_id,
            fulfillment_reference=payload.fulfillment_reference,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    if redemption is None:
        raise HTTPException(status_code=404, detail="Redemption not found")
    await session.commit()
    return {"id": str(redemption.id), "status": redemption.status}



@router.post("/admin/notify-monthly-expiry", dependencies=[Depends(require_admin)])
async def notify_points_expiring_this_month(
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await notify_monthly_points_expiry(session, limit=1000)

@router.get("/admin/monthly-notices", dependencies=[Depends(require_admin)])
async def list_monthly_notices(
    status: str = Query(
        default="failed",
        pattern="^(sending|sent|failed|retry_pending)$",
    ),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    notices = (await session.scalars(
        select(LoyaltyMonthlyNotice)
        .where(LoyaltyMonthlyNotice.status == status)
        .order_by(LoyaltyMonthlyNotice.created_at.asc())
        .limit(100)
    )).all()
    return [
        {
            "id": str(item.id),
            "telegram_id": item.telegram_id,
            "cycle_month": item.cycle_month,
            "points_snapshot": item.points_snapshot,
            "status": item.status,
            "last_error": item.last_error,
            "last_attempt_at": item.last_attempt_at.isoformat() if item.last_attempt_at else None,
            "created_at": item.created_at.isoformat() if item.created_at else None,
            "sent_at": item.sent_at.isoformat() if item.sent_at else None,
        }
        for item in notices
    ]


@router.post(
    "/admin/monthly-notices/{notice_id}/requeue",
    dependencies=[Depends(require_admin)],
)
async def requeue_monthly_notice(
    notice_id: UUID,
    payload: MonthlyNoticeRequeueRequest,
    session: AsyncSession = Depends(get_session),
) -> dict:
    if not payload.delivery_confirmed_not_sent:
        raise HTTPException(
            status_code=409,
            detail="Explicit confirmation that Telegram did not deliver this notice is required",
        )
    if not payload.reconciliation_reference.strip():
        raise HTTPException(status_code=422, detail="A non-empty reconciliation reference is required")

    notice = await session.scalar(
        select(LoyaltyMonthlyNotice)
        .where(LoyaltyMonthlyNotice.id == notice_id)
        .with_for_update()
    )
    if notice is None:
        raise HTTPException(status_code=404, detail="Monthly notice not found")
    if notice.status not in ("failed", "sending"):
        raise HTTPException(status_code=409, detail="Only failed or ambiguous notices can be reviewed")

    current = datetime.now(UTC)
    if notice.status == "sending":
        last_attempt = notice.last_attempt_at or notice.created_at
        if last_attempt is not None and last_attempt > current - timedelta(minutes=15):
            raise HTTPException(
                status_code=409,
                detail="A monthly notice attempt is still active; wait at least 15 minutes before reconciliation",
            )
    if (
        notice.cycle_month != current.strftime("%Y-%m")
        or current.day != monthrange(current.year, current.month)[1]
        or current.hour < 20
    ):
        raise HTTPException(
            status_code=409,
            detail="The monthly expiry notice retry window has closed",
        )

    previous_status = notice.status
    notice.status = "retry_pending"
    session.add(AuditEvent(
        actor_id="admin",
        action="loyalty.monthly_expiry_notice_requeued",
        resource_type="loyalty_monthly_notice",
        resource_id=str(notice_id),
        event_metadata={
            "previous_status": previous_status,
            "reconciliation_reference": payload.reconciliation_reference,
            "delivery_confirmed_not_sent": True,
        },
    ))
    await session.commit()

    try:
        return await retry_monthly_points_notice(
            session,
            notice_id=notice_id,
            reconciliation_reference=payload.reconciliation_reference,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None

