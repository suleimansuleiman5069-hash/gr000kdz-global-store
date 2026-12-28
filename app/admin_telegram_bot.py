"""Polling runner for the existing RBAC/MFA-protected Admin Control Center.

The dispatcher and all command handlers are shared with the authenticated webhook
integration. This module deliberately contains no parallel authorization model.
"""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot

from app.core.config import settings
from app.modules.admin.bot import admin_dp


async def main() -> None:
    if settings.admin_telegram_mode != "polling":
        raise RuntimeError("Set ADMIN_TELEGRAM_MODE=polling before starting the admin-bot profile")
    if not settings.admin_telegram_bot_token:
        raise RuntimeError("ADMIN_TELEGRAM_BOT_TOKEN is required to start the admin bot")

    bot = Bot(token=settings.admin_telegram_bot_token)
    try:
        # Preserve queued updates when switching the bot from webhook to polling.
        await bot.delete_webhook(drop_pending_updates=False)
        await admin_dp.start_polling(
            bot,
            allowed_updates=admin_dp.resolve_used_update_types(),
        )
    finally:
        await bot.session.close()


if __name__ == "__main__":
    logging.basicConfig(level=settings.log_level)
    asyncio.run(main())
