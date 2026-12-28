from __future__ import annotations

import os
from datetime import UTC, datetime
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
                await session.flush()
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


@pytest.mark.asyncio
async def test_reviewed_monthly_notice_retry_is_audited_and_idempotently_stateful(monkeypatch):
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is not configured")

    delivered: list[tuple[int, str]] = []

    class FakeBotSession:
        async def close(self):
            return None

    class FakeBot:
        def __init__(self, token: str):
            assert token == "test-telegram-token"
            self.session = FakeBotSession()

        async def send_message(self, *, chat_id: int, text: str):
            delivered.append((chat_id, text))

    monkeypatch.setattr(notifications, "Bot", FakeBot)
    monkeypatch.setattr(notifications.settings, "telegram_bot_token", "test-telegram-token")

    engine = create_async_engine(database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    telegram_id = 8_300_000_000_000_000_000 + (uuid4().int % 10_000_000)
    notice_id = uuid4()
    cycle_month = "2026-12"

    try:
        async with factory() as session:
            async with session.begin():
                session.add(TelegramUser(telegram_id=telegram_id, username="notice_retry_test"))
                await session.flush()
                session.add(LoyaltyMonthlyNotice(
                    id=notice_id,
                    telegram_id=telegram_id,
                    cycle_month=cycle_month,
                    points_snapshot=7,
                    status="retry_pending",
                ))

        async with factory() as session:
            result = await notifications.retry_monthly_points_notice(
                session,
                notice_id=notice_id,
                reconciliation_reference="support-case-2026-12-001",
            )

        assert result == {"id": str(notice_id), "status": "sent", "points": 7}
        assert len(delivered) == 1
        assert delivered[0][0] == telegram_id
        assert "2026-12" in delivered[0][1]
        assert "7 loyalty point(s)" not in delivered[0][1]

        async with factory() as session:
            notice = await session.scalar(
                select(LoyaltyMonthlyNotice).where(LoyaltyMonthlyNotice.id == notice_id)
            )
            assert notice.status == "sent"
            assert notice.sent_at is not None
            assert notice.last_attempt_at is not None
            audit = (await session.scalars(
                select(AuditEvent).where(
                    AuditEvent.resource_id == str(notice_id),
                    AuditEvent.action == "loyalty.monthly_expiry_notice_retry_sent",
                )
            )).one()
            assert audit.event_metadata["reconciliation_reference"] == "support-case-2026-12-001"

    finally:
        async with factory() as session:
            async with session.begin():
                await session.execute(
                    delete(AuditEvent).where(AuditEvent.resource_id == str(notice_id))
                )
                await session.execute(
                    delete(LoyaltyMonthlyNotice).where(LoyaltyMonthlyNotice.id == notice_id)
                )
                await session.execute(
                    delete(TelegramUser).where(TelegramUser.telegram_id == telegram_id)
                )
        await engine.dispose()
