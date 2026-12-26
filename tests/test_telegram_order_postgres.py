import asyncio
import os
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.models import AuditEvent, Order, Product, Supplier, SupplierOffer, TelegramUser
from app.modules.orders.telegram_service import (
    TelegramOrderConflict,
    TelegramProductUnavailable,
    create_telegram_unpaid_order,
    get_telegram_order_detail,
)


@pytest.mark.asyncio
async def test_telegram_order_is_unpaid_and_idempotent() -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is not configured")

    engine = create_async_engine(database_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    telegram_id = 8_100_000_000_000_000_000 + (uuid4().int % 100_000_000_000_000_000)
    second_telegram_id = 8_200_000_000_000_000_000 + (uuid4().int % 10_000_000_000_000_000)
    supplier_id, product_id, offer_id = uuid4(), uuid4(), uuid4()
    sku = f"TG-{uuid4().hex[:12].upper()}"
    token = uuid4().hex[:18]
    try:
        async with factory() as session:
            async with session.begin():
                user = TelegramUser(telegram_id=telegram_id, username="buyer")
                supplier = Supplier(
                    id=supplier_id,
                    supplier_code=f"TEST-{uuid4().hex[:8]}",
                    name="Isolated test supplier",
                    active=True,
                    settlement_terms_documented=True,
                    supplier_metadata={"settlement_terms_reference": "test-terms"},
                )
                product = Product(
                    id=product_id,
                    sku=sku,
                    title="Test physical product",
                    product_type="physical",
                    status="published",
                    base_price_minor=1200,
                    currency="USD",
                    product_metadata={
                        "pricing_verified": True,
                        "pricing_source_offer_id": str(offer_id),
                        "pricing_verified_cost_reference": "test-offer-verification",
                        "pricing_review_reference": "test-pricing-review",
                        "pricing_components_minor": {
                            "supplier_cost": 1000,
                            "shipping_cost": 0,
                            "mandatory_fees": 0,
                        },
                        "availability_verified": True,
                        "availability_verification_reference": "test-market-evidence",
                        "availability_scope": "countries",
                        "available_countries": ["DZ"],
                        "excluded_countries": [],
                    },
                )
                offer = SupplierOffer(
                    id=offer_id,
                    supplier_id=supplier_id,
                    product_id=product_id,
                    supplier_offer_code=f"OFFER-{uuid4().hex[:8]}",
                    supplier_cost_minor=1000,
                    shipping_cost_minor=0,
                    mandatory_fees_minor=0,
                    currency="USD",
                    availability_scope="countries",
                    available_countries=["DZ"],
                    excluded_countries=[],
                    status="verified",
                    verification_reference="test-offer-verification",
                    verified_at=datetime.now(UTC),
                )
                session.add_all([user, supplier, product, offer])

        async with factory() as session:
            async with session.begin():
                first = await create_telegram_unpaid_order(
                    session,
                    telegram_id=telegram_id,
                    username="buyer",
                    product_id=product_id,
                    destination_country="DZ",
                    request_token=token,
                )
        async with factory() as session:
            async with session.begin():
                replay = await create_telegram_unpaid_order(
                    session,
                    telegram_id=telegram_id,
                    username="buyer",
                    product_id=product_id,
                    destination_country="DZ",
                    request_token=token,
                )

        assert first["id"] == replay["id"]
        assert first["status"] == "PAYMENT_PENDING"
        assert first["payment_status"] == "unpaid"

        async with factory() as session:
            own_detail = await get_telegram_order_detail(
                session, telegram_id=telegram_id, order_id=UUID(first["id"])
            )
            foreign_detail = await get_telegram_order_detail(
                session, telegram_id=second_telegram_id, order_id=UUID(first["id"])
            )
            assert own_detail is not None
            assert [event["status"] for event in own_detail["timeline"]] == [
                "CREATED", "PRICE_VALIDATED", "PAYMENT_PENDING"
            ]
            assert "supplier_id" not in own_detail
            assert foreign_detail is None

        async with factory() as session:
            async with session.begin():
                other_customer_order = await create_telegram_unpaid_order(
                    session,
                    telegram_id=second_telegram_id,
                    username="other_buyer",
                    product_id=product_id,
                    destination_country="DZ",
                    request_token=token,
                )
        assert other_customer_order["id"] != first["id"]

        concurrent_token = uuid4().hex[:18]

        async def create_concurrent_request() -> dict:
            async with factory() as session:
                async with session.begin():
                    return await create_telegram_unpaid_order(
                        session,
                        telegram_id=telegram_id,
                        username="buyer",
                        product_id=product_id,
                        destination_country="DZ",
                        request_token=concurrent_token,
                    )

        concurrent_results = await asyncio.gather(
            create_concurrent_request(), create_concurrent_request()
        )
        assert concurrent_results[0]["id"] == concurrent_results[1]["id"]

        unavailable_token = uuid4().hex[:18]
        async with factory() as session:
            with pytest.raises(TelegramProductUnavailable):
                await create_telegram_unpaid_order(
                    session,
                    telegram_id=telegram_id,
                    username="buyer",
                    product_id=product_id,
                    destination_country="FR",
                    request_token=unavailable_token,
                )
            rejected_order = await session.scalar(
                select(Order).where(
                    Order.idempotency_key == f"telegram:{telegram_id}:{unavailable_token}"
                )
            )
            assert rejected_order is None
            await session.rollback()

        async with factory() as session:
            order = await session.scalar(
                select(Order).where(Order.idempotency_key == f"telegram:{telegram_id}:{token}")
            )
            assert order is not None
            assert order.telegram_id == telegram_id
            assert order.order_metadata["payment_enabled"] is False
            assert order.order_metadata["supplier_submission_enabled"] is False
            assert order.order_metadata["fulfillment_enabled"] is False
            assert order.supplier_id is None
            audit_actions = set((await session.scalars(
                select(AuditEvent.action).where(AuditEvent.resource_id == str(order.id))
            )).all())
            assert audit_actions == {"order.created", "order.state.transitioned"}
            with pytest.raises(TelegramOrderConflict):
                await create_telegram_unpaid_order(
                    session,
                    telegram_id=telegram_id,
                    username="buyer",
                    product_id=product_id,
                    destination_country="FR",
                    request_token=token,
                )
    finally:
        async with factory() as session:
            async with session.begin():
                order_ids = (await session.scalars(
                    select(Order.id).where(
                        Order.telegram_id.in_([telegram_id, second_telegram_id])
                    )
                )).all()
                for order_id in order_ids:
                    await session.execute(
                        delete(AuditEvent).where(AuditEvent.resource_id == str(order_id))
                    )
                await session.execute(
                    delete(Order).where(
                        Order.telegram_id.in_([telegram_id, second_telegram_id])
                    )
                )
                await session.execute(
                    delete(TelegramUser).where(
                        TelegramUser.telegram_id.in_([telegram_id, second_telegram_id])
                    )
                )
                await session.execute(delete(SupplierOffer).where(SupplierOffer.id == offer_id))
                await session.execute(delete(Product).where(Product.id == product_id))
                await session.execute(delete(Supplier).where(Supplier.id == supplier_id))
        await engine.dispose()
