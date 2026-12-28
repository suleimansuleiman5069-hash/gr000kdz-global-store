from datetime import UTC, datetime

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramNetworkError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.notifications.models import NotificationDelivery


async def deliver_telegram_notification(
    session: AsyncSession, *, recipient_telegram_id: int, message: str, idempotency_key: str
) -> NotificationDelivery:
    if not settings.telegram_bot_token:
        raise ValueError("Store Telegram bot is not configured; notification was not attempted.")
    existing = await session.scalar(
        select(NotificationDelivery).where(
            NotificationDelivery.idempotency_key == idempotency_key
        ).with_for_update()
    )
    if existing is not None:
        return existing
    delivery = NotificationDelivery(
        idempotency_key=idempotency_key,
        recipient_telegram_id=recipient_telegram_id,
        message=message,
        status="pending",
        attempt_count=1,
        last_attempt_at=datetime.now(UTC),
    )
    session.add(delivery)
    await session.commit()

    bot = None
    try:
        bot = Bot(token=settings.telegram_bot_token)
        await bot.send_message(chat_id=recipient_telegram_id, text=message)
    except (TelegramNetworkError, TimeoutError, OSError) as exc:
        delivery.status = "unknown"
        delivery.error_code = type(exc).__name__[:128]
    except TelegramAPIError as exc:
        delivery.status = "failed"
        delivery.error_code = type(exc).__name__[:128]
    else:
        delivery.status = "sent"
        delivery.sent_at = datetime.now(UTC)
        delivery.error_code = None
    finally:
        if bot is not None:
            await bot.session.close()
    await session.commit()
    return delivery
