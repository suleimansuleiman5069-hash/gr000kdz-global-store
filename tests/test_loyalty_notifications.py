from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from app.core.config import settings
from app.modules.loyalty.notifications import notify_monthly_points_expiry


@pytest.mark.asyncio
async def test_monthly_notice_runs_only_on_last_day_after_20_utc(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", None)
    session = AsyncMock()
    before_last_day = await notify_monthly_points_expiry(
        session, now=datetime(2026, 12, 30, 22, 0, tzinfo=UTC)
    )
    before_notice_hour = await notify_monthly_points_expiry(
        session, now=datetime(2026, 12, 31, 19, 59, tzinfo=UTC)
    )
    assert before_last_day["eligible"] is False
    assert before_notice_hour["eligible"] is False
    session.scalars.assert_not_awaited()


@pytest.mark.asyncio
async def test_monthly_notice_is_eligible_on_month_end_after_20_utc(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", None)
    session = AsyncMock()
    result = await notify_monthly_points_expiry(
        session, now=datetime(2026, 12, 31, 20, 0, tzinfo=UTC)
    )
    assert result["eligible"] is True
    assert result["cycle_month"] == "2026-12"
    assert result["notified"] == 0
