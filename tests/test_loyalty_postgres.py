from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.models import (
    AgentApplication,
    AuditEvent,
    LoyaltyLedgerEntry,
    Order,
    Product,
    Referral,
    RewardRedemption,
    TelegramUser,
)
from app.modules.loyalty.service import (
    apply_agent_review,
    loyalty_summary,
    record_successful_purchase,
    request_redemption,
    review_redemption,
    verify_referral_social,
)


@pytest.mark.asyncio
async def test_referral_qualification_agent_rewards_and_redemptions():
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is not configured")

    engine = create_async_engine(database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    normal_referrer = 8_000_000_000_000_000_000 + (uuid4().int % 100_000_000_000_000_000)
    normal_referred = 8_100_000_000_000_000_000 + (uuid4().int % 100_000_000_000_000_000)
    agent_referrer = 8_200_000_000_000_000_000 + (uuid4().int % 100_000_000_000_000_000)
    agent_referred = 8_300_000_000_000_000_000 + (uuid4().int % 100_000_000_000_000_000)
    sku = f"LOYALTY-{uuid4().hex[:10].upper()}"
    normal_order_id, agent_order_id, agent_wholesale_order_id, discount_order_id = (
        uuid4(), uuid4(), uuid4(), uuid4()
    )
    normal_referral_id, agent_referral_id = uuid4(), uuid4()
    try:
        async with factory() as session:
            async with session.begin():
                session.add_all([
                    TelegramUser(telegram_id=normal_referrer, username="normal_referrer", referral_code=f"N{uuid4().hex[:12]}"),
                    TelegramUser(telegram_id=normal_referred, username="normal_referred"),
                    TelegramUser(
                        telegram_id=agent_referrer,
                        username="agent_referrer",
                        referral_code=f"A{uuid4().hex[:12]}",
                        agent_status="pending",
                    ),
                    TelegramUser(telegram_id=agent_referred, username="agent_referred"),
                    Product(
                        sku=sku,
                        title="Loyalty integration test product",
                        product_type="digital",
                        status="published",
                        base_price_minor=10_000,
                        currency="USD",
                        product_metadata={},
                    ),
                ])
                await session.flush()
                session.add(AgentApplication(
                    id=uuid4(),
                    telegram_id=agent_referrer,
                    application_note="Integration test",
                    status="pending",
                ))
                session.add_all([
                    Referral(
                        id=normal_referral_id,
                        referrer_telegram_id=normal_referrer,
                        referred_telegram_id=normal_referred,
                        referral_code="NORMALTEST",
                    ),
                    Referral(
                        id=agent_referral_id,
                        referrer_telegram_id=agent_referrer,
                        referred_telegram_id=agent_referred,
                        referral_code="AGENTTEST",
                    ),
                    Order(
                        id=normal_order_id,
                        idempotency_key=f"loyalty-normal-{uuid4().hex}",
                        telegram_id=normal_referred,
                        product_sku=sku,
                        destination_country="DZ",
                        status="PAYMENT_CONFIRMED",
                        amount_minor=10_000,
                        currency="USD",
                        payment_status="confirmed",
                        order_metadata={},
                    ),
                    Order(
                        id=discount_order_id,
                        idempotency_key=f"loyalty-discount-{uuid4().hex}",
                        telegram_id=normal_referrer,
                        product_sku=sku,
                        destination_country="DZ",
                        status="PAYMENT_PENDING",
                        amount_minor=10_000,
                        currency="USD",
                        payment_status="unpaid",
                        order_metadata={},
                    ),
                    Order(
                        id=agent_order_id,
                        idempotency_key=f"loyalty-agent-first-{uuid4().hex}",
                        telegram_id=agent_referred,
                        product_sku=sku,
                        destination_country="DZ",
                        status="PAYMENT_CONFIRMED",
                        amount_minor=10_000,
                        currency="USD",
                        payment_status="confirmed",
                        order_metadata={},
                    ),
                    Order(
                        id=agent_wholesale_order_id,
                        idempotency_key=f"loyalty-agent-wholesale-{uuid4().hex}",
                        telegram_id=agent_referred,
                        product_sku=sku,
                        destination_country="DZ",
                        status="PAYMENT_CONFIRMED",
                        amount_minor=10_000,
                        currency="USD",
                        payment_status="confirmed",
                        order_metadata={},
                    ),
                ])

        async with factory() as session:
            async with session.begin():
                await verify_referral_social(
                    session,
                    referral_id=normal_referral_id,
                    x_verified=True,
                    x_reference="admin-reviewed-x",
                    facebook_verified=True,
                    facebook_reference="admin-reviewed-facebook",
                )
                await record_successful_purchase(
                    session,
                    referred_telegram_id=normal_referred,
                    order_id=normal_order_id,
                    wholesale=False,
                )
                await verify_referral_social(
                    session,
                    referral_id=agent_referral_id,
                    x_verified=True,
                    x_reference="admin-reviewed-x-agent",
                    facebook_verified=True,
                    facebook_reference="admin-reviewed-facebook-agent",
                )
                await record_successful_purchase(
                    session,
                    referred_telegram_id=agent_referred,
                    order_id=agent_order_id,
                    wholesale=False,
                )
                await record_successful_purchase(
                    session,
                    referred_telegram_id=agent_referred,
                    order_id=agent_wholesale_order_id,
                    wholesale=True,
                )

        async with factory() as session:
            async with session.begin():
                agent_referral = await session.scalar(
                    select(Referral).where(Referral.id == agent_referral_id)
                )
                assert agent_referral.status == "pending"
                await apply_agent_review(
                    session, telegram_id=agent_referrer, approved=True
                )

        async with factory() as session:
            normal_summary = await loyalty_summary(session, normal_referrer)
            agent_summary = await loyalty_summary(session, agent_referrer)
            assert normal_summary["points"] == 1
            assert agent_summary["points"] == 10
            assert normal_summary["qualified_referrals"] == 1
            assert agent_summary["qualified_referrals"] == 1

        async with factory() as session:
            async with session.begin():
                session.add_all([
                    LoyaltyLedgerEntry(
                        id=uuid4(),
                        telegram_id=normal_referrer,
                        points_delta=100,
                        cycle_month=datetime.now(UTC).strftime("%Y-%m"),
                        entry_type="test_seed",
                        status="posted",
                        idempotency_key=f"loyalty-test-seed-normal:{uuid4()}",
                    ),
                    LoyaltyLedgerEntry(
                        id=uuid4(),
                        telegram_id=agent_referrer,
                        points_delta=40,
                        cycle_month=datetime.now(UTC).strftime("%Y-%m"),
                        entry_type="test_seed",
                        status="posted",
                        idempotency_key=f"loyalty-test-seed-agent:{uuid4()}",
                    ),
                    LoyaltyLedgerEntry(
                        id=uuid4(),
                        telegram_id=normal_referrer,
                        points_delta=500,
                        cycle_month="2026-11",
                        entry_type="expired_cycle_test",
                        status="posted",
                        idempotency_key=f"loyalty-test-expired-cycle:{uuid4()}",
                    ),
                ])
        async with factory() as session:
            async with session.begin():
                discount_order = await session.scalar(
                    select(Order).where(Order.id == discount_order_id)
                )
                discount_key = f"discount:{uuid4()}"
                discount = await request_redemption(
                    session,
                    telegram_id=normal_referrer,
                    reward_type="discount",
                    points=20,
                    idempotency_key=discount_key,
                    order_id=discount_order_id,
                )
                duplicate_discount = await request_redemption(
                    session,
                    telegram_id=normal_referrer,
                    reward_type="discount",
                    points=20,
                    idempotency_key=discount_key,
                    order_id=discount_order_id,
                )
                assert duplicate_discount.id == discount.id
                assert discount.status == "approved"
                assert discount.amount_minor == 3_000
                assert discount_order.amount_minor == 7_000
                usdt = await request_redemption(
                    session,
                    telegram_id=agent_referrer,
                    reward_type="usdt",
                    points=30,
                    idempotency_key=f"usdt:{uuid4()}",
                )
                assert usdt.status == "pending"
                assert usdt.amount_minor == 2_700
                assert usdt.currency == "USDT"
        async with factory() as session:
            normal_summary = await loyalty_summary(session, normal_referrer)
            agent_summary = await loyalty_summary(session, agent_referrer)
            assert normal_summary["points"] == 81
            assert agent_summary["points"] == 20

    finally:
        async with factory() as session:
            async with session.begin():
                await session.execute(delete(AuditEvent).where(
                    AuditEvent.resource_id.in_([
                        str(normal_referral_id), str(agent_referral_id)
                    ])
                ))
                await session.execute(delete(LoyaltyLedgerEntry).where(
                    LoyaltyLedgerEntry.telegram_id.in_([
                        normal_referrer, normal_referred, agent_referrer, agent_referred
                    ])
                ))
                await session.execute(delete(RewardRedemption).where(
                    RewardRedemption.telegram_id.in_([
                        normal_referrer, normal_referred, agent_referrer, agent_referred
                    ])
                ))
                await session.execute(delete(Referral).where(
                    Referral.id.in_([normal_referral_id, agent_referral_id])
                ))
                await session.execute(delete(AgentApplication).where(
                    AgentApplication.telegram_id == agent_referrer
                ))
                await session.execute(delete(Order).where(
                    Order.id.in_([normal_order_id, agent_order_id, agent_wholesale_order_id, discount_order_id])
                ))
                await session.execute(delete(Product).where(Product.sku == sku))
                await session.execute(delete(TelegramUser).where(
                    TelegramUser.telegram_id.in_([
                        normal_referrer, normal_referred, agent_referrer, agent_referred
                    ])
                ))
        await engine.dispose()



@pytest.mark.asyncio
async def test_expired_vip_is_removed_and_audited():
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    engine = create_async_engine(database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    telegram_id = 8_400_000_000_000_000_000 + (uuid4().int % 100_000_000_000_000_000)
    try:
        async with factory() as session:
            async with session.begin():
                session.add(TelegramUser(
                    telegram_id=telegram_id,
                    username="expired_vip_test",
                    vip_level=2,
                    vip_expires_at=datetime.now(UTC) - timedelta(days=1),
                ))
        async with factory() as session:
            async with session.begin():
                summary = await loyalty_summary(session, telegram_id)
                assert summary["vip_level"] == 0
                assert summary["vip_expires_at"] is None
        async with factory() as session:
            async with session.begin():
                user = await session.scalar(
                    select(TelegramUser).where(TelegramUser.telegram_id == telegram_id)
                )
                assert user.vip_level == 0
                assert user.vip_expires_at is None
                event = await session.scalar(
                    select(AuditEvent).where(
                        AuditEvent.action == "vip.expired",
                        AuditEvent.resource_id == str(telegram_id),
                    )
                )
                assert event is not None
    finally:
        async with factory() as session:
            async with session.begin():
                await session.execute(delete(AuditEvent).where(
                    AuditEvent.resource_id == str(telegram_id)
                ))
                await session.execute(delete(TelegramUser).where(
                    TelegramUser.telegram_id == telegram_id
                ))
        await engine.dispose()


@pytest.mark.asyncio
async def test_rejected_redemption_restores_points_to_original_expiry_cycle():
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is not configured")

    engine = create_async_engine(database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    telegram_id = 8_700_000_000_000_000_000 + (uuid4().int % 10_000_000)
    redemption_id = uuid4()
    cycle_month = "2026-11"
    idempotency_key = f"cross-cycle-redemption:{uuid4().hex}"

    try:
        async with factory() as session:
            async with session.begin():
                session.add(TelegramUser(
                    telegram_id=telegram_id,
                    username="cross_cycle_redemption_test",
                ))
                session.add(RewardRedemption(
                    id=redemption_id,
                    telegram_id=telegram_id,
                    reward_type="usdt",
                    points=30,
                    amount_minor=2700,
                    currency="USDT",
                    status="pending",
                    idempotency_key=idempotency_key,
                    redemption_metadata={"manual_fulfillment_required": True},
                ))
                session.add(LoyaltyLedgerEntry(
                    id=uuid4(),
                    telegram_id=telegram_id,
                    points_delta=-30,
                    cycle_month=cycle_month,
                    entry_type="redemption_reserved",
                    status="posted",
                    idempotency_key=f"redemption:{idempotency_key}",
                    reference_type="redemption",
                    reference_id=str(redemption_id),
                ))

        async with factory() as session:
            redemption = await review_redemption(
                session,
                redemption_id=redemption_id,
                approved=False,
            )
            assert redemption is not None
            assert redemption.status == "rejected"
            await session.commit()

        async with factory() as session:
            release = await session.scalar(
                select(LoyaltyLedgerEntry).where(
                    LoyaltyLedgerEntry.reference_id == str(redemption_id),
                    LoyaltyLedgerEntry.entry_type == "redemption_released",
                )
            )
            assert release is not None
            assert release.points_delta == 30
            assert release.cycle_month == cycle_month

    finally:
        async with factory() as session:
            async with session.begin():
                await session.execute(
                    delete(AuditEvent).where(AuditEvent.resource_id == str(redemption_id))
                )
                await session.execute(
                    delete(LoyaltyLedgerEntry).where(
                        LoyaltyLedgerEntry.reference_id == str(redemption_id)
                    )
                )
                await session.execute(
                    delete(RewardRedemption).where(RewardRedemption.id == redemption_id)
                )
                await session.execute(
                    delete(TelegramUser).where(TelegramUser.telegram_id == telegram_id)
                )
        await engine.dispose()
