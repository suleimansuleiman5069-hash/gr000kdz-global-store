from __future__ import annotations

import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.models import TelegramUser
from app.modules.admin.models import AdminUser
from app.modules.loyalty.service import request_redemption, submit_agent_application
from app.modules.orders.telegram_service import (
    TelegramCustomerSuspended,
    create_telegram_unpaid_order,
)


@pytest.mark.asyncio
async def test_suspended_customer_cannot_order_apply_as_agent_or_redeem_rewards():
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is not configured")

    engine = create_async_engine(database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    telegram_id = 8_500_000_000_000_000_000 + (uuid4().int % 500_000_000_000_000_000)
    admin_id = uuid4()
    now = datetime.now(UTC)

    try:
        async with factory() as session, session.begin():
            session.add(AdminUser(
                id=admin_id,
                telegram_user_id=8_000_000_000_000_000_000 + (uuid4().int % 500_000_000_000_000_000),
                display_name="Customer suspension integration test",
                status="active",
            ))
            await session.flush()
            session.add(TelegramUser(
                telegram_id=telegram_id,
                username=f"suspended_{uuid4().hex[:10]}",
                account_status="suspended",
                suspended_at=now,
                suspended_by_admin_id=admin_id,
                suspension_reason="Automated integration test suspension",
            ))
            await session.flush()

            with pytest.raises(TelegramCustomerSuspended):
                await create_telegram_unpaid_order(
                    session,
                    telegram_id=telegram_id,
                    username=None,
                    product_id=uuid4(),
                    destination_country="US",
                    request_token=uuid4().hex[:16],
                )

            with pytest.raises(ValueError, match="account is suspended"):
                await submit_agent_application(
                    session,
                    telegram_id=telegram_id,
                    note="This application must be blocked",
                )

            with pytest.raises(ValueError, match="account is suspended"):
                await request_redemption(
                    session,
                    telegram_id=telegram_id,
                    reward_type="usdt",
                    points=30,
                    idempotency_key=f"suspended-test:{uuid4().hex}",
                )
    finally:
        await engine.dispose()
