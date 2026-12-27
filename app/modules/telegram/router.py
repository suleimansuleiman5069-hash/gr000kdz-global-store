"""Authenticated Telegram webhook endpoint for Cloudflare-hosted FastAPI."""
from __future__ import annotations

import json
import logging
import re
import secrets

from aiogram import Bot
from aiogram.types import Update
from fastapi import APIRouter, Header, HTTPException, Request

from app.core.config import settings
from app.telegram_bot import dp

router = APIRouter(prefix="/webhooks", tags=["telegram"])
logger = logging.getLogger(__name__)
MAX_WEBHOOK_BODY_BYTES = 1_048_576


@router.post("/telegram")
async def telegram_webhook(
    request: Request,
    secret_token: str | None = Header(
        default=None, alias="X-Telegram-Bot-Api-Secret-Token"
    ),
) -> dict[str, bool]:
    bot_token = settings.telegram_bot_token
    webhook_secret = settings.telegram_webhook_secret
    if (
        not bot_token
        or not webhook_secret
        or not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", webhook_secret)
    ):
        raise HTTPException(status_code=503, detail="Telegram webhook is not configured")

    if not secret_token or not secrets.compare_digest(secret_token, webhook_secret):
        raise HTTPException(status_code=401, detail="Invalid Telegram webhook authentication")

    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(status_code=415, detail="Telegram webhook requires application/json")

    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > MAX_WEBHOOK_BODY_BYTES:
                raise HTTPException(status_code=413, detail="Telegram update payload is too large")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid Content-Length") from None

    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_WEBHOOK_BODY_BYTES:
            raise HTTPException(status_code=413, detail="Telegram update payload is too large")

    try:
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise TypeError("Telegram update must be a JSON object")
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid Telegram update payload") from None

    bot = Bot(token=bot_token)
    try:
        update = Update.model_validate(payload, context={"bot": bot})
        await dp.feed_update(bot, update)
    except Exception:
        logger.exception("Telegram webhook update processing failed")
        raise HTTPException(status_code=500, detail="Telegram update processing failed") from None
    finally:
        await bot.session.close()

    return {"ok": True}
