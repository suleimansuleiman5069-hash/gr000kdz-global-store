import hashlib
from itertools import pairwise
import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.models import AuditEvent, Order
from app.core.order_guardian import initial_order_states
from app.core.security import require_admin
from app.modules.products.service import get_customer_product_by_sku, normalize_country_code

router = APIRouter(prefix="/orders", tags=["orders"])


class OrderCreate(BaseModel):
    idempotency_key: str = Field(min_length=16, max_length=255)
    product_sku: str = Field(min_length=3, max_length=64)
    destination_country: str = Field(min_length=2, max_length=2, pattern="^[A-Za-z]{2}$")


def _order_view(order: Order) -> dict:
    return {
        "id": str(order.id), "product_sku": order.product_sku,
        "destination_country": order.destination_country, "status": order.status,
        "payment_status": order.payment_status, "amount_minor": order.amount_minor,
        "currency": order.currency,
        "created_at": order.created_at.isoformat() if order.created_at else None,
    }


@router.post("", status_code=201, dependencies=[Depends(require_admin)])
async def create_order(payload: OrderCreate, session: AsyncSession = Depends(get_session)) -> dict:
    country = normalize_country_code(payload.destination_country)
    request_data = {
        "idempotency_key": payload.idempotency_key,
        "product_sku": payload.product_sku,
        "destination_country": country,
    }
    request_hash = hashlib.sha256(
        json.dumps(request_data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    existing = await session.scalar(
        select(Order).where(Order.idempotency_key == payload.idempotency_key)
    )
    if existing:
        if (existing.order_metadata or {}).get("request_hash") != request_hash:
            raise HTTPException(status_code=409, detail="Idempotency key reused with different input")
        return _order_view(existing)

    product = await get_customer_product_by_sku(
        session, payload.product_sku, destination_country=country
    )
    if product is None:
        raise HTTPException(
            status_code=404,
            detail="Product not found or not verified for the destination country",
        )
    if (product.product_metadata or {}).get("fulfillment_mode") == "internal_digital":
        raise HTTPException(
            status_code=409,
            detail="Internal digital orders must be created through the official Telegram bot so delivery ownership is verified",
        )

    initial_states = initial_order_states()
    order = Order(
        idempotency_key=payload.idempotency_key, product_sku=product.sku,
        supplier_id=None, destination_country=country,
        status=initial_states[-1].value, amount_minor=product.base_price_minor,
        currency=product.currency, payment_status="unpaid",
        order_metadata={"request_hash": request_hash, "payment_provider": None},
    )
    session.add(order)
    session.add(AuditEvent(
        actor_id="admin_api", action="order.created", resource_type="order",
        resource_id=payload.idempotency_key,
        event_metadata={
            "product_sku": product.sku,
            "destination_country": country,
            "payment_status": "unpaid",
            "status": initial_states[0].value,
        },
    ))
    for source_state, target_state in pairwise(initial_states):
        session.add(AuditEvent(
            actor_id="order_guardian",
            action="order.state.transitioned",
            resource_type="order",
            resource_id=payload.idempotency_key,
            event_metadata={
                "from_status": source_state.value,
                "to_status": target_state.value,
                "evidence": "verified_product_price_and_destination",
            },
        ))
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = await session.scalar(
            select(Order).where(Order.idempotency_key == payload.idempotency_key)
        )
        if existing and (existing.order_metadata or {}).get("request_hash") == request_hash:
            return _order_view(existing)
        raise HTTPException(status_code=409, detail="Order idempotency conflict")
    await session.refresh(order)
    return _order_view(order)
