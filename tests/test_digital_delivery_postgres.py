from __future__ import annotations

import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.models import (
    AuditEvent,
    DigitalAsset,
    DigitalDeliveryOutbox,
    Order,
    Product,
    TelegramUser,
)
from app.modules.digital_delivery import service as digital_delivery_service
from app.modules.digital_delivery.service import (
    deliver_pending_digital_order,
    enqueue_digital_delivery,
)
from app.modules.payments.ledger import post_payment_capture


@pytest.mark.asyncio
async def test_delivery_refreshes_locked_outbox_state_before_sending(monkeypatch):
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is not configured")

    monkeypatch.setattr(digital_delivery_service.settings, "digital_delivery_enabled", True)
    engine = create_async_engine(database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    telegram_id = 8_600_000_000_000_000_000 + (uuid4().int % 10_000_000)
    sku = f"DELIVERY-LOCK-{uuid4().hex[:10].upper()}"
    order_id = uuid4()

    try:
        async with factory() as session, session.begin():
            session.add(TelegramUser(telegram_id=telegram_id, username="delivery_lock_test"))
            session.add(Product(
                sku=sku,
                title="Delivery lock integration test",
                product_type="digital",
                status="published",
                base_price_minor=100,
                currency="USD",
                product_metadata={"fulfillment_mode": "internal_digital"},
            ))
            await session.flush()
            session.add(Order(
                id=order_id,
                idempotency_key=f"delivery-lock:{uuid4().hex}",
                telegram_id=telegram_id,
                product_sku=sku,
                destination_country="DZ",
                status="DIGITAL_DELIVERY_PENDING",
                amount_minor=100,
                currency="USD",
                payment_status="confirmed",
                order_metadata={},
            ))
            await session.flush()
            session.add(DigitalDeliveryOutbox(
                id=uuid4(),
                order_id=order_id,
                telegram_id=telegram_id,
                status="pending",
                attempts=0,
            ))

        async with factory() as stale_session:
            stale_outbox = await stale_session.scalar(
                select(DigitalDeliveryOutbox).where(
                    DigitalDeliveryOutbox.order_id == order_id
                )
            )
            assert stale_outbox.status == "pending"

            async with factory() as concurrent_session:
                await concurrent_session.execute(
                    update(DigitalDeliveryOutbox)
                    .where(DigitalDeliveryOutbox.order_id == order_id)
                    .values(status="sent", delivered_at=datetime.now(UTC))
                )
                await concurrent_session.commit()

            result = await deliver_pending_digital_order(
                stale_session, order_id=order_id
            )
            assert result is True
            assert stale_outbox.status == "sent"

    finally:
        async with factory() as session, session.begin():
            await session.execute(
                delete(DigitalDeliveryOutbox).where(
                    DigitalDeliveryOutbox.order_id == order_id
                )
            )
            await session.execute(delete(Order).where(Order.id == order_id))
            await session.execute(delete(Product).where(Product.sku == sku))
            await session.execute(
                delete(TelegramUser).where(TelegramUser.telegram_id == telegram_id)
            )
        await engine.dispose()


@pytest.mark.asyncio
async def test_verified_paid_digital_order_can_be_reconciled_into_delivery_outbox(monkeypatch):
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

        async def send_document(self, *, chat_id: int, document, caption: str):
            delivered.append(chat_id)

    monkeypatch.setattr(digital_delivery_service, "Bot", FakeBot)
    monkeypatch.setattr(digital_delivery_service.settings, "telegram_bot_token", "test-telegram-token")
    monkeypatch.setattr(digital_delivery_service.settings, "digital_delivery_enabled", True)

    engine = create_async_engine(database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    telegram_id = 8_650_000_000_000_000_000 + (uuid4().int % 10_000_000)
    sku = f"DIGITAL-RECONCILE-{uuid4().hex[:10].upper()}"
    order_id = uuid4()
    asset_id = uuid4()
    asset_path = "app/assets/digital/DIGITAL-ZERO-CAPITAL-CHECKLIST.md"

    try:
        async with factory() as session, session.begin():
            session.add(TelegramUser(
                telegram_id=telegram_id,
                username="digital_reconcile_test",
            ))
            product = Product(
                sku=sku,
                title="Digital reconciliation integration test",
                product_type="digital",
                status="published",
                base_price_minor=100,
                currency="USD",
                product_metadata={"fulfillment_mode": "internal_digital"},
            )
            session.add(product)
            await session.flush()
            session.add(DigitalAsset(
                id=asset_id,
                product_id=product.id,
                title="Approved test asset",
                asset_type="markdown",
                storage_path=asset_path,
                content_hash=None,
                license_type="original",
                quality_passed=True,
                rights_cleared=True,
            ))
            session.add(Order(
                id=order_id,
                idempotency_key=f"digital-reconcile:{uuid4().hex}",
                telegram_id=telegram_id,
                product_sku=sku,
                destination_country="WW",
                status="PAYMENT_CONFIRMED",
                amount_minor=100,
                currency="USD",
                payment_status="confirmed",
                order_metadata={
                    "payment_verified": True,
                    "nowpayments_payment_id": f"test-payment-{uuid4().hex}",
                },
            ))
            await session.flush()

        async with factory() as session:
            order = await session.scalar(select(Order).where(Order.id == order_id))
            product = await session.scalar(select(Product).where(Product.sku == sku))
            capture = await post_payment_capture(
                session,
                order_id=order.id,
                payment_id=order.order_metadata["nowpayments_payment_id"],
                amount_minor=order.amount_minor,
                currency=order.currency,
            )
            order_metadata = dict(order.order_metadata or {})
            order_metadata["ledger_capture_transaction_id"] = capture["transaction_id"]
            order.order_metadata = order_metadata
            queued = await enqueue_digital_delivery(session, order=order, product=product)
            await session.commit()
            assert queued is True
            assert order.status == "DIGITAL_DELIVERY_PENDING"
            delivered_ok = await deliver_pending_digital_order(session, order_id=order_id)
            assert delivered_ok is True

        assert delivered == [telegram_id]

        async with factory() as session:
            outbox = await session.scalar(
                select(DigitalDeliveryOutbox).where(DigitalDeliveryOutbox.order_id == order_id)
            )
            asset = await session.scalar(
                select(DigitalAsset).where(DigitalAsset.id == asset_id)
            )
            assert outbox is not None
            assert outbox.status == "sent"
            assert outbox.attempts == 1
            assert outbox.last_attempt_at is not None
            assert outbox.delivered_at is not None
            assert asset.content_hash is not None
            assert len(asset.content_hash) == 64
            event = await session.scalar(
                select(AuditEvent).where(
                    AuditEvent.resource_id == str(order_id),
                    AuditEvent.action == "digital_delivery.queued",
                )
            )
            assert event is not None

    finally:
        async with factory() as session, session.begin():
            await session.execute(
                delete(AuditEvent).where(AuditEvent.resource_id == str(order_id))
            )
            await session.execute(
                delete(DigitalDeliveryOutbox).where(DigitalDeliveryOutbox.order_id == order_id)
            )
            await session.execute(delete(Order).where(Order.id == order_id))
            await session.execute(delete(DigitalAsset).where(DigitalAsset.id == asset_id))
            await session.execute(delete(Product).where(Product.sku == sku))
            await session.execute(
                delete(TelegramUser).where(TelegramUser.telegram_id == telegram_id)
            )
        await engine.dispose()
