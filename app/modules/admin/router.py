"""Authenticated, idempotent webhook endpoint for the dedicated GR000KdZ Admin Bot."""
from __future__ import annotations

import logging
import re
import secrets
from datetime import UTC, datetime, timedelta

from aiogram import Bot
from aiogram.types import Update
from fastapi import APIRouter, Header, HTTPException, Request
from sqlalchemy import and_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import settings
from app.core.database import get_session_factory
from app.modules.admin.bot import admin_dp
from app.modules.admin.models import AdminTelegramUpdate

router = APIRouter(prefix="/webhooks", tags=["admin-telegram"])
logger = logging.getLogger(__name__)
UPDATE_LEASE = timedelta(minutes=2)


async def _claim_update(update_id: int) -> bool:
    now = datetime.now(UTC)
    factory = get_session_factory()
    async with factory() as session, session.begin():
        statement = (
            pg_insert(AdminTelegramUpdate)
            .values(
                update_id=update_id,
                status="processing",
                lease_until=now + UPDATE_LEASE,
            )
            .on_conflict_do_update(
                index_elements=[AdminTelegramUpdate.update_id],
                set_={"status": "processing", "lease_until": now + UPDATE_LEASE},
                where=and_(
                    AdminTelegramUpdate.status == "processing",
                    AdminTelegramUpdate.lease_until <= now,
                ),
            )
            .returning(AdminTelegramUpdate.update_id)
        )
        return await session.scalar(statement) is not None


async def _mark_update_processed(update_id: int) -> None:
    factory = get_session_factory()
    async with factory() as session, session.begin():
        await session.execute(
            update(AdminTelegramUpdate)
            .where(
                AdminTelegramUpdate.update_id == update_id,
                AdminTelegramUpdate.status == "processing",
            )
            .values(status="processed", lease_until=None, processed_at=datetime.now(UTC))
        )


async def _release_update_lease(update_id: int) -> None:
    factory = get_session_factory()
    async with factory() as session, session.begin():
        await session.execute(
            update(AdminTelegramUpdate)
            .where(
                AdminTelegramUpdate.update_id == update_id,
                AdminTelegramUpdate.status == "processing",
            )
            .values(lease_until=datetime.now(UTC))
        )


@router.post("/admin-telegram")
async def admin_telegram_webhook(
    request: Request,
    secret_token: str | None = Header(default=None, alias="X-Telegram-Bot-Api-Secret-Token"),
) -> dict[str, bool]:
    if settings.admin_telegram_mode != "webhook":
        raise HTTPException(status_code=503, detail="Admin Telegram webhook mode is disabled")
    bot_token = settings.admin_telegram_bot_token
    webhook_secret = settings.admin_telegram_webhook_secret
    if (
        not bot_token
        or not webhook_secret
        or not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", webhook_secret)
    ):
        raise HTTPException(status_code=503, detail="Admin Telegram webhook is not configured")
    if not secret_token or not secrets.compare_digest(secret_token, webhook_secret):
        raise HTTPException(status_code=401, detail="Invalid Admin Telegram webhook authentication")
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise TypeError("Telegram update must be an object")
        bot = Bot(token=bot_token)
        try:
            telegram_update = Update.model_validate(payload, context={"bot": bot})
            if not await _claim_update(telegram_update.update_id):
                return {"ok": True, "duplicate": True}
            try:
                await admin_dp.feed_update(bot, telegram_update)
            except Exception:
                await _release_update_lease(telegram_update.update_id)
                raise
            await _mark_update_processed(telegram_update.update_id)
        finally:
            await bot.session.close()
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid Admin Telegram update") from None
    except Exception:
        logger.exception("Admin Telegram webhook processing failed")
        raise HTTPException(status_code=500, detail="Admin Telegram update processing failed") from None
    return {"ok": True, "duplicate": False}
