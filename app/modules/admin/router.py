"""Authenticated webhook endpoint for the dedicated GR000KdZ Admin Bot."""
from __future__ import annotations

import logging
import re
import secrets

from aiogram import Bot
from aiogram.types import Update
from fastapi import APIRouter, Header, HTTPException, Request

from app.core.config import settings
from app.modules.admin.bot import admin_dp

router = APIRouter(prefix="/webhooks", tags=["admin-telegram"])
logger = logging.getLogger(__name__)


@router.post("/admin-telegram")
async def admin_telegram_webhook(
    request: Request,
    secret_token: str | None = Header(default=None, alias="X-Telegram-Bot-Api-Secret-Token"),
) -> dict[str, bool]:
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
            update = Update.model_validate(payload, context={"bot": bot})
            await admin_dp.feed_update(bot, update)
        finally:
            await bot.session.close()
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid Admin Telegram update") from None
    except Exception:
        logger.exception("Admin Telegram webhook processing failed")
        raise HTTPException(status_code=500, detail="Admin Telegram update processing failed") from None
    return {"ok": True}
