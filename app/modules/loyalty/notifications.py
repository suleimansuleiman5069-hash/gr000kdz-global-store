"""Monthly point-expiry reminders; point balances reset by cycle_month at UTC month change."""
from __future__ import annotations

import logging
from calendar import monthrange
from datetime import UTC, datetime
from uuid import UUID, uuid4

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.models import AuditEvent, LoyaltyLedgerEntry, LoyaltyMonthlyNotice, TelegramUser

logger = logging.getLogger(__name__)


async def notify_monthly_points_expiry(
    session: AsyncSession,
    *,
    now: datetime | None = None,
    limit: int = 500,
) -> dict[str, int | bool | str]:
    current = now or datetime.now(UTC)
    current = current.astimezone(UTC)
    cycle_month = current.strftime("%Y-%m")
    last_day = monthrange(current.year, current.month)[1]
    if current.day != last_day or current.hour < 20:
        return {
            "eligible": False,
            "cycle_month": cycle_month,
            "notified": 0,
            "failed": 0,
            "skipped": 0,
        }
    if not settings.telegram_bot_token:
        return {
            "eligible": True,
            "cycle_month": cycle_month,
            "notified": 0,
            "failed": 0,
            "skipped": 0,
        }

    positive_balances = (
        select(LoyaltyLedgerEntry.telegram_id)
        .where(
            LoyaltyLedgerEntry.cycle_month == cycle_month,
            LoyaltyLedgerEntry.status == "posted",
        )
        .group_by(LoyaltyLedgerEntry.telegram_id)
        .having(func.sum(LoyaltyLedgerEntry.points_delta) > 0)
        .subquery()
    )
    telegram_ids = (await session.scalars(
        select(TelegramUser.telegram_id)
        .join(
            positive_balances,
            positive_balances.c.telegram_id == TelegramUser.telegram_id,
        )
        .where(
            ~select(LoyaltyMonthlyNotice.id).where(
                LoyaltyMonthlyNotice.telegram_id == TelegramUser.telegram_id,
                LoyaltyMonthlyNotice.cycle_month == cycle_month,
            ).exists(),
        )
        .order_by(TelegramUser.telegram_id.asc())
        .limit(max(1, min(limit, 1000)))
    )).all()

    notified = failed = skipped = 0
    bot = Bot(token=settings.telegram_bot_token)
    try:
        for telegram_id in telegram_ids:
            user = await session.scalar(
                select(TelegramUser)
                .where(TelegramUser.telegram_id == telegram_id)
                .with_for_update()
            )
            if user is None:
                skipped += 1
                continue
            points = int(await session.scalar(
                select(func.coalesce(func.sum(LoyaltyLedgerEntry.points_delta), 0)).where(
                    LoyaltyLedgerEntry.telegram_id == telegram_id,
                    LoyaltyLedgerEntry.status == "posted",
                    LoyaltyLedgerEntry.cycle_month == cycle_month,
                )
            ) or 0)
            if points <= 0:
                skipped += 1
                await session.commit()
                continue

            existing = await session.scalar(
                select(LoyaltyMonthlyNotice)
                .where(
                    LoyaltyMonthlyNotice.telegram_id == telegram_id,
                    LoyaltyMonthlyNotice.cycle_month == cycle_month,
                )
                .with_for_update()
            )
            if existing is not None:
                skipped += 1
                await session.commit()
                continue

            notice = LoyaltyMonthlyNotice(
                id=uuid4(),
                telegram_id=telegram_id,
                cycle_month=cycle_month,
                points_snapshot=points,
                status="sending",
                last_attempt_at=datetime.now(UTC),
            )
            session.add(notice)
            notice_id = notice.id
            await session.commit()

            message = (
                f"Reminder: loyalty points from {cycle_month} expire at 23:59 UTC today. "
                "Open Rewards to check your latest balance and redeem eligible points.\n\n"
                f"تذكير: تنتهي صلاحية نقاط دورة {cycle_month} عند الساعة 23:59 بتوقيت UTC اليوم. "
                "افتح قسم المكافآت لمعرفة رصيدك الحالي واستخدام نقاطك.\n\n"
                f"Rappel : les points de la période {cycle_month} expirent aujourd'hui à 23:59 UTC. "
                "Ouvrez Récompenses pour consulter votre solde actuel et utiliser vos points."
            )
            try:
                await bot.send_message(chat_id=telegram_id, text=message)
            except TelegramAPIError as exc:
                notice.status = "failed"
                notice.last_error = type(exc).__name__[:255]
                session.add(AuditEvent(
                    actor_id="loyalty",
                    action="loyalty.monthly_expiry_notice_failed",
                    resource_type="loyalty_monthly_notice",
                    resource_id=str(notice_id),
                    event_metadata={"cycle_month": cycle_month, "error_type": type(exc).__name__},
                ))
                failed += 1
            else:
                notice.status = "sent"
                notice.sent_at = datetime.now(UTC)
                notice.last_error = None
                session.add(AuditEvent(
                    actor_id="loyalty",
                    action="loyalty.monthly_expiry_notice_sent",
                    resource_type="loyalty_monthly_notice",
                    resource_id=str(notice_id),
                    event_metadata={"cycle_month": cycle_month, "points": points},
                ))
                notified += 1
            await session.commit()
    finally:
        await bot.session.close()

    return {
        "eligible": True,
        "cycle_month": cycle_month,
        "notified": notified,
        "failed": failed,
        "skipped": skipped,
    }


async def retry_monthly_points_notice(
    session: AsyncSession,
    *,
    notice_id: UUID,
    reconciliation_reference: str,
) -> dict[str, int | str]:
    """Retry one notice only after an administrator confirms it was not delivered."""
    if not settings.telegram_bot_token:
        raise ValueError("telegram_bot_not_configured")

    notice = await session.scalar(
        select(LoyaltyMonthlyNotice)
        .where(LoyaltyMonthlyNotice.id == notice_id)
        .with_for_update()
    )
    if notice is None:
        raise ValueError("monthly_notice_not_found")
    if notice.status != "retry_pending":
        raise ValueError("monthly_notice_not_queued_for_retry")

    telegram_id = notice.telegram_id
    points = notice.points_snapshot
    cycle_month = notice.cycle_month
    notice.status = "sending"
    notice.last_error = None
    notice.last_attempt_at = datetime.now(UTC)
    await session.commit()

    message = (
        f"Reminder: loyalty points from {cycle_month} expire at 23:59 UTC today. "
        "Open Rewards to check your latest balance and redeem eligible points.\\n\\n"
        f"تذكير: تنتهي صلاحية نقاط دورة {cycle_month} عند الساعة 23:59 بتوقيت UTC اليوم. "
        "افتح قسم المكافآت لمعرفة رصيدك الحالي واستخدام نقاطك.\\n\\n"
        f"Rappel : les points de la période {cycle_month} expirent aujourd'hui à 23:59 UTC. "
        "Ouvrez Récompenses pour consulter votre solde actuel et utiliser vos points."
    )
    bot = Bot(token=settings.telegram_bot_token)
    try:
        await bot.send_message(chat_id=telegram_id, text=message)
    except TelegramAPIError as exc:
        notice.status = "failed"
        notice.last_error = type(exc).__name__[:255]
        session.add(AuditEvent(
            actor_id="loyalty",
            action="loyalty.monthly_expiry_notice_retry_failed",
            resource_type="loyalty_monthly_notice",
            resource_id=str(notice_id),
            event_metadata={
                "cycle_month": cycle_month,
                "error_type": type(exc).__name__,
                "reconciliation_reference": reconciliation_reference,
            },
        ))
        await session.commit()
        logger.warning(
            "Reviewed monthly loyalty notice retry failed for notice %s (%s)",
            notice_id,
            type(exc).__name__,
        )
        return {"id": str(notice_id), "status": "failed", "points": points}
    else:
        notice.status = "sent"
        notice.sent_at = datetime.now(UTC)
        notice.last_error = None
        session.add(AuditEvent(
            actor_id="loyalty",
            action="loyalty.monthly_expiry_notice_retry_sent",
            resource_type="loyalty_monthly_notice",
            resource_id=str(notice_id),
            event_metadata={
                "cycle_month": cycle_month,
                "points": points,
                "reconciliation_reference": reconciliation_reference,
            },
        ))
        await session.commit()
        return {"id": str(notice_id), "status": "sent", "points": points}
    finally:
        await bot.session.close()
