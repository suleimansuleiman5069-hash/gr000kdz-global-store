import hashlib
import json

from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.models import AuditEvent, Order, OrderEvent, Product
from app.core.order_service import (
    OrderIdempotencyConflict,
    OrderNotFound,
    OrderTransitionConflict,
    cancel_unpaid_order,
)
from app.core.security import require_admin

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
    request_data = payload.model_dump()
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

    product = await session.scalar(
        select(Product).where(Product.sku == payload.product_sku, Product.status == "published")
    )
    if product is None:
        raise HTTPException(status_code=404, detail="Published product not found")

    order = Order(
        idempotency_key=payload.idempotency_key, product_sku=product.sku,
        supplier_id=None, destination_country=payload.destination_country.upper(),
        status="pending_payment", amount_minor=product.base_price_minor,
        currency=product.currency, payment_status="unpaid",
        order_metadata={"request_hash": request_hash, "payment_provider": None},
    )
    session.add(order)
    session.add(AuditEvent(
        actor_id="admin_api", action="order.created_unpaid", resource_type="order",
        resource_id=payload.idempotency_key,
        event_metadata={"product_sku": product.sku, "payment_status": "unpaid"},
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



class OrderCancel(BaseModel):
    reason: str = Field(min_length=5, max_length=255)

    @field_validator("reason")
    @classmethod
    def normalize_reason(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 5:
            raise ValueError("Cancellation reason must contain at least five non-space characters.")
        return normalized


@router.post("/{order_id}/cancel", dependencies=[Depends(require_admin)])
async def cancel_order(
    order_id: UUID,
    payload: OrderCancel,
    idempotency_key: str = Header(
        alias="Idempotency-Key",
        min_length=16,
        max_length=255,
    ),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        return await cancel_unpaid_order(
            session,
            order_id=order_id,
            idempotency_key=idempotency_key,
            reason=payload.reason,
        )
    except OrderNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (OrderTransitionConflict, OrderIdempotencyConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{order_id}/events", dependencies=[Depends(require_admin)])
async def get_order_events(
    order_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> dict:
    order = await session.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    result = await session.scalars(
        select(OrderEvent)
        .where(OrderEvent.order_id == order_id)
        .order_by(OrderEvent.created_at.asc(), OrderEvent.id.asc())
    )
    return {
        "order_id": str(order_id),
        "events": [
            {
                "event_id": str(event.id),
                "action": event.action,
                "from_status": event.from_status,
                "to_status": event.to_status,
                "reason": event.reason,
                "created_at": event.created_at.isoformat() if event.created_at else None,
            }
            for event in result.all()
        ],
    }
