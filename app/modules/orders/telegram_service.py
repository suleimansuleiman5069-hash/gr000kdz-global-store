"""Telegram-originated unpaid order creation.

This service records a verified product request only. It never creates invoices,
confirms payment, contacts suppliers, or performs fulfillment.
"""
from __future__ import annotations

import hashlib
import json
import re
from itertools import pairwise
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import AuditEvent, DigitalDeliveryOutbox, Order, TelegramUser
from app.core.order_guardian import initial_order_states
from app.modules.products.service import get_customer_product_by_id, normalize_country_code
from app.modules.users.service import upsert_telegram_user


class TelegramOrderConflict(ValueError):
    """The idempotency token was replayed with different request data."""


class TelegramProductUnavailable(ValueError):
    """The product is no longer eligible for the selected destination."""


class TelegramCustomerSuspended(ValueError):
    """A suspended customer cannot create new orders."""



def _order_view(order: Order) -> dict:
    return {
        "id": str(order.id),
        "product_sku": order.product_sku,
        "destination_country": order.destination_country,
        "status": order.status,
        "payment_status": order.payment_status,
        "amount_minor": order.amount_minor,
        "currency": order.currency,
        "created_at": order.created_at.isoformat() if order.created_at else None,
    }


async def get_telegram_order_detail(
    session: AsyncSession,
    *,
    telegram_id: int,
    order_id: UUID,
) -> dict | None:
    """Return only the authenticated customer's order and a sanitized timeline."""
    order = await session.scalar(
        select(Order).where(Order.id == order_id, Order.telegram_id == telegram_id)
    )
    if order is None:
        return None

    events = (await session.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.resource_type == "order",
            AuditEvent.resource_id == str(order.id),
            AuditEvent.action.in_(("order.created", "order.state.transitioned", "payment.confirmed")),
        )
        .order_by(AuditEvent.created_at.asc(), AuditEvent.id.asc())
        .limit(20)
    )).all()
    status_order = {
        "CREATED": 0, "PRICE_VALIDATED": 1, "PAYMENT_PENDING": 2,
        "PAYMENT_CONFIRMED": 3, "DIGITAL_DELIVERY_PENDING": 4,
        "SUPPLIER_SUBMITTED": 4, "PROCESSING": 5,
        "COMPLETED": 6, "FAILED": 7, "REFUND_PENDING": 8, "REFUNDED": 9,
    }
    timeline = []
    for event in events:
        metadata = event.event_metadata if isinstance(event.event_metadata, dict) else {}
        status = metadata.get("to_status") or metadata.get("status")
        if event.action == "payment.confirmed":
            status = "PAYMENT_CONFIRMED"
        if isinstance(status, str):
            sequence = metadata.get("sequence")
            if not isinstance(sequence, int):
                sequence = status_order.get(status, 1_000_000)
            timeline.append({
                "status": status,
                "created_at": event.created_at.isoformat() if event.created_at else None,
                "sequence": sequence,
            })
    timeline.sort(key=lambda item: (item["created_at"] or "", item["sequence"]))
    deduplicated = []
    seen_events = set()
    for item in timeline:
        fingerprint = (item["status"], item["created_at"])
        if fingerprint in seen_events:
            continue
        seen_events.add(fingerprint)
        item.pop("sequence", None)
        deduplicated.append(item)
    timeline = deduplicated
    metadata = dict(order.order_metadata or {})
    delivery = await session.scalar(
        select(DigitalDeliveryOutbox).where(DigitalDeliveryOutbox.order_id == order.id)
    )
    delivery_status = (
        delivery.status if delivery is not None
        else "awaiting_payment" if order.payment_status != "confirmed"
        else "manual_review"
    )
    return {
        **_order_view(order),
        "timeline": timeline,
        "invoice_creation_state": metadata.get("invoice_creation_state"),
        "delivery_status": delivery_status,
    }


async def create_telegram_unpaid_order(
    session: AsyncSession,
    *,
    telegram_id: int,
    username: str | None,
    product_id: UUID,
    destination_country: str,
    request_token: str,
) -> dict:
    """Create or replay one Telegram order, scoped to the Telegram identity."""
    country = normalize_country_code(destination_country)
    if not re.fullmatch(r"[A-Za-z0-9_-]{12,24}", request_token):
        raise ValueError("Invalid order request token")
    if country is None:
        raise ValueError("A concrete destination country is required")

    await upsert_telegram_user(session, telegram_id, username)
    idempotency_key = f"telegram:{telegram_id}:{request_token}"
    request_data = {
        "telegram_id": telegram_id,
        "product_id": str(product_id),
        "destination_country": country,
    }
    request_hash = hashlib.sha256(
        json.dumps(request_data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()

    existing = await session.scalar(
        select(Order).where(Order.idempotency_key == idempotency_key)
    )
    if existing is not None:
        if (existing.order_metadata or {}).get("request_hash") != request_hash:
            raise TelegramOrderConflict("Order request token was reused with different input")
        return _order_view(existing)

    customer = await session.get(TelegramUser, telegram_id)
    if customer is not None and customer.account_status == "suspended":
        raise TelegramCustomerSuspended(
            "This account is suspended. Contact support to request a review."
        )

    product = await get_customer_product_by_id(
        session, product_id, destination_country=country
    )
    if product is None:
        raise TelegramProductUnavailable(
            "Product is no longer published and verified for this destination"
        )

    states = initial_order_states()
    order = Order(
        idempotency_key=idempotency_key,
        telegram_id=telegram_id,
        product_sku=product.sku,
        supplier_id=None,
        destination_country=country,
        status=states[-1].value,
        amount_minor=product.base_price_minor,
        currency=product.currency,
        payment_status="unpaid",
        order_metadata={
            "request_hash": request_hash,
            "channel": "telegram",
            "telegram_id": telegram_id,
            "payment_provider": None,
            "payment_enabled": False,
            "supplier_submission_enabled": False,
            "fulfillment_mode": (product.product_metadata or {}).get("fulfillment_mode", "supplier"),
            "fulfillment_enabled": (product.product_metadata or {}).get("fulfillment_mode") == "internal_digital",
        },
    )

    try:
        async with session.begin_nested():
            session.add(order)
            await session.flush()
            session.add(AuditEvent(
                actor_id=f"telegram:{telegram_id}",
                action="order.created",
                resource_type="order",
                resource_id=str(order.id),
                event_metadata={
                    "channel": "telegram",
                    "product_sku": product.sku,
                    "destination_country": country,
                    "payment_status": "unpaid",
                    "status": states[0].value,
                },
            ))
            for source_state, target_state in pairwise(states):
                session.add(AuditEvent(
                    actor_id="order_guardian",
                    action="order.state.transitioned",
                    resource_type="order",
                    resource_id=str(order.id),
                    event_metadata={
                        "from_status": source_state.value,
                        "to_status": target_state.value,
                        "evidence": "verified_product_price_and_destination",
                        "payment_enabled": False,
                        "fulfillment_enabled": False,
                    },
                ))
            await session.flush()
    except IntegrityError:
        existing = await session.scalar(
            select(Order).where(Order.idempotency_key == idempotency_key)
        )
        if existing is None:
            raise
        if (existing.order_metadata or {}).get("request_hash") != request_hash:
            raise TelegramOrderConflict(
                "Order request token was reused with different input"
            )
        return _order_view(existing)

    return _order_view(order)
