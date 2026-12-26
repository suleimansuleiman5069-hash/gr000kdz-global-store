from __future__ import annotations

import os
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import String, cast, delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.models import (
    AuditEvent,
    LoyaltyLedgerEntry,
    LoyaltyMonthlyNotice,
    TelegramUser,
)
from app.modules.loyalty import notifications


@pytest.mark.asyncio
async def test_monthly_notice_batches_do_not_starve_users_after_first_batch(monkeypatch):
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is not configured")

    delivered: list[int] = []

    class FakeBotSession:
        async def close(self):
            return None

    class FakeBot:
        def __init__(self, token: str):
            assert token == "test-telegram-token"
            self.session = FakeBotSession()

        async def send_message(self, *, chat_id: int, text: str):
            delivered.append(chat_id)

    monkeypatch.setattr(notifications, "Bot", FakeBot)
    monkeypatch.setattr(notifications.settings, "telegram_bot_token", "test-telegram-token")

    engine = create_async_engine(database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    zero_base_telegram_id = 8_400_000_000_000_000_000 + (uuid4().int % 10_000_000)
    zero_balance_ids = [zero_base_telegram_id + index for index in range(500)]
    positive_base_telegram_id = 8_500_000_000_000_000_000 + (uuid4().int % 10_000_000)
    positive_ids = [positive_base_telegram_id + index for index in range(501)]
    telegram_ids = zero_balance_ids + positive_ids
    cycle_month = "2026-12"
    now = datetime(2026, 12, 31, 20, 0, tzinfo=UTC)

    try:
        async with factory() as session:
            async with session.begin():
                session.add_all(
                    TelegramUser(telegram_id=telegram_id, username=f"batch_{index}")
                    for index, telegram_id in enumerate(telegram_ids)
                )
                session.add_all(
                    LoyaltyLedgerEntry(
                        id=uuid4(),
                        telegram_id=telegram_id,
                        points_delta=1,
                        cycle_month=cycle_month,
                        entry_type="batch_test",
                        status="posted",
                        idempotency_key=f"monthly-notice-batch:{uuid4().hex}",
                    )
                    for telegram_id in positive_ids
                )
                session.add_all(
                    LoyaltyLedgerEntry(
                        id=uuid4(),
                        telegram_id=telegram_id,
                        points_delta=delta,
                        cycle_month=cycle_month,
                        entry_type="zero_balance_batch_test",
                        status="posted",
                        idempotency_key=f"monthly-notice-zero:{uuid4().hex}",
                    )
                    for telegram_id in zero_balance_ids
                    for delta in (1, -1)
                )

        async with factory() as session:
            first_batch = await notifications.notify_monthly_points_expiry(
                session, now=now, limit=500
            )
        async with factory() as session:
            second_batch = await notifications.notify_monthly_points_expiry(
                session, now=now, limit=500
            )

        assert first_batch["notified"] == 500
        assert second_batch["notified"] == 1
        assert len(delivered) == 501
        assert len(set(delivered)) == 501
        assert set(delivered) == set(positive_ids)
        assert not set(delivered).intersection(zero_balance_ids)

    finally:
        async with factory() as session:
            async with session.begin():
                notice_ids = select(cast(LoyaltyMonthlyNotice.id, String)).where(
                    LoyaltyMonthlyNotice.telegram_id.in_(telegram_ids),
                    LoyaltyMonthlyNotice.cycle_month == cycle_month,
                )
                await session.execute(
                    delete(AuditEvent).where(AuditEvent.resource_id.in_(notice_ids))
                )
                await session.execute(
                    delete(LoyaltyMonthlyNotice).where(
                        LoyaltyMonthlyNotice.telegram_id.in_(telegram_ids),
                        LoyaltyMonthlyNotice.cycle_month == cycle_month,
                    )
                )
                await session.execute(
                    delete(LoyaltyLedgerEntry).where(
                        LoyaltyLedgerEntry.telegram_id.in_(telegram_ids),
                        LoyaltyLedgerEntry.cycle_month == cycle_month,
                    )
                )
                await session.execute(
                    delete(TelegramUser).where(TelegramUser.telegram_id.in_(telegram_ids))
                )
        await engine.dispose()
