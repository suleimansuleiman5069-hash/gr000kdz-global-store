"""Admin controls for retrying verified digital deliveries."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_session
from app.core.models import AuditEvent, DigitalDeliveryOutbox, Order, Product
from app.core.order_guardian import OrderStatus
from app.core.security import require_admin
from app.modules.digital_delivery.service import (
    deliver_pending_digital_order,
    enqueue_digital_delivery,
    retry_pending_digital_deliveries,
)

router = APIRouter(prefix="/fulfillment", tags=["fulfillment"])


class RequeueDigitalDeliveryRequest(BaseModel):
    reconciliation_reference: str = Field(min_length=8, max_length=255)
    delivery_confirmed_not_sent: bool = False


class EnqueueDigitalDeliveryRequest(BaseModel):
    reconciliation_reference: str = Field(min_length=8, max_length=255)


@router.post("/admin/retry-digital-deliveries", dependencies=[Depends(require_admin)])
async def retry_digital_deliveries(
    session: AsyncSession = Depends(get_session),
) -> dict[str, int]:
    if not settings.digital_delivery_enabled:
        raise HTTPException(status_code=503, detail="Digital delivery is disabled")
    return await retry_pending_digital_deliveries(session, limit=50)


@router.get("/admin/digital-deliveries", dependencies=[Depends(require_admin)])
async def list_digital_deliveries(
    status: str = Query(default="failed", pattern="^(pending|sending|sent|failed)$"),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    rows = (await session.scalars(
        select(DigitalDeliveryOutbox)
        .where(DigitalDeliveryOutbox.status == status)
        .order_by(DigitalDeliveryOutbox.created_at.asc())
        .limit(100)
    )).all()
    return [
        {
            "order_id": str(row.order_id),
            "telegram_id": row.telegram_id,
            "status": row.status,
            "attempts": row.attempts,
            "last_error": row.last_error,
            "last_attempt_at": row.last_attempt_at.isoformat() if row.last_attempt_at else None,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "delivered_at": row.delivered_at.isoformat() if row.delivered_at else None,
        }
        for row in rows
    ]


@router.post(
    "/admin/digital-deliveries/{order_id}/requeue",
    dependencies=[Depends(require_admin)],
)
async def requeue_digital_delivery(
    order_id: UUID,
    payload: RequeueDigitalDeliveryRequest,
    session: AsyncSession = Depends(get_session),
) -> dict:
    if not settings.digital_delivery_enabled:
        raise HTTPException(status_code=503, detail="Digital delivery is disabled")
    row = await session.scalar(
        select(DigitalDeliveryOutbox)
        .where(DigitalDeliveryOutbox.order_id == order_id)
        .with_for_update()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Digital delivery not found")
    if row.status not in ("failed", "sending"):
        raise HTTPException(status_code=409, detail="Only failed or ambiguous deliveries can be reviewed")
    if not payload.delivery_confirmed_not_sent:
        raise HTTPException(
            status_code=409,
            detail="Explicit confirmation that Telegram did not deliver this document is required",
        )
    if not payload.reconciliation_reference.strip():
        raise HTTPException(status_code=422, detail="A non-empty reconciliation reference is required")
    if row.status == "sending":
        current = datetime.now(UTC)
        last_attempt = row.last_attempt_at or row.created_at
        if last_attempt is not None and last_attempt > current - timedelta(minutes=15):
            raise HTTPException(
                status_code=409,
                detail="A document delivery attempt is still active; wait at least 15 minutes before reconciliation",
            )
    order = await session.scalar(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    if (
        order is None
        or order.payment_status != "confirmed"
        or order.status != OrderStatus.DIGITAL_DELIVERY_PENDING.value
        or (order.order_metadata or {}).get("payment_verified") is not True
    ):
        raise HTTPException(status_code=409, detail="Order is not eligible for digital redelivery")
    previous_status = row.status
    previous_attempts = row.attempts
    row.status = "pending"
    row.attempts = 0
    row.last_error = None
    session.add(AuditEvent(
        actor_id="admin",
        action="digital_delivery.requeued",
        resource_type="order",
        resource_id=str(order_id),
        event_metadata={
            "previous_delivery_status": previous_status,
            "previous_attempts": previous_attempts,
            "reconciliation_reference": payload.reconciliation_reference,
            "delivery_confirmed_not_sent": True,
        },
    ))
    await session.commit()
    return {"order_id": str(order_id), "status": row.status}

@router.get(
    "/admin/unqueueable-digital-orders",
    dependencies=[Depends(require_admin)],
)
async def list_unqueued_digital_orders(
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    existing_outbox = select(DigitalDeliveryOutbox.order_id).where(
        DigitalDeliveryOutbox.order_id == Order.id
    ).exists()
    rows = (await session.execute(
        select(Order)
        .join(Product, Product.sku == Order.product_sku)
        .where(
            Order.payment_status == "confirmed",
            Order.status == OrderStatus.PAYMENT_CONFIRMED.value,
            Product.product_metadata["fulfillment_mode"].astext == "internal_digital",
            Order.order_metadata["payment_verified"].astext == "true",
            ~existing_outbox,
        )
        .order_by(Order.created_at.asc(), Order.id.asc())
        .limit(100)
    )).all()
    return [
        {
            "order_id": str(order.id),
            "telegram_id": order.telegram_id,
            "product_sku": order.product_sku,
            "amount_minor": order.amount_minor,
            "currency": order.currency,
            "created_at": order.created_at.isoformat() if order.created_at else None,
        }
        for order in rows
    ]


@router.post(
    "/admin/orders/{order_id}/enqueue-digital-delivery",
    dependencies=[Depends(require_admin)],
)
async def enqueue_verified_digital_order(
    order_id: UUID,
    payload: EnqueueDigitalDeliveryRequest,
    session: AsyncSession = Depends(get_session),
) -> dict:
    if not settings.digital_delivery_enabled:
        raise HTTPException(status_code=503, detail="Digital delivery is disabled")
    if not payload.reconciliation_reference.strip():
        raise HTTPException(status_code=422, detail="A non-empty reconciliation reference is required")
    order = await session.scalar(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    payment_metadata = dict(order.order_metadata or {})
    if (
        order.payment_status != "confirmed"
        or order.status != OrderStatus.PAYMENT_CONFIRMED.value
        or order.telegram_id is None
        or payment_metadata.get("payment_verified") is not True
    ):
        raise HTTPException(status_code=409, detail="Only verified, unqueued Telegram payments can be reconciled")

    existing = await session.scalar(
        select(DigitalDeliveryOutbox)
        .where(DigitalDeliveryOutbox.order_id == order_id)
        .with_for_update()
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="A delivery outbox record already exists")

    product = await session.scalar(
        select(Product).where(Product.sku == order.product_sku)
    )
    if product is None or (product.product_metadata or {}).get("fulfillment_mode") != "internal_digital":
        raise HTTPException(status_code=409, detail="Order is not an internal digital product")

    queued = await enqueue_digital_delivery(session, order=order, product=product)
    if not queued:
        session.add(AuditEvent(
            actor_id="admin",
            action="digital_delivery.reconciliation_blocked",
            resource_type="order",
            resource_id=str(order_id),
            event_metadata={
                "reconciliation_reference": payload.reconciliation_reference,
                "reason": "verified_asset_or_delivery_gate_failed",
            },
        ))
        await session.commit()
        raise HTTPException(status_code=409, detail="Digital asset verification failed; order remains in manual review")

    session.add(AuditEvent(
        actor_id="admin",
        action="digital_delivery.reconciliation_queued",
        resource_type="order",
        resource_id=str(order_id),
        event_metadata={"reconciliation_reference": payload.reconciliation_reference},
    ))
    await session.commit()

    await deliver_pending_digital_order(session, order_id=order_id)
    outbox = await session.scalar(
        select(DigitalDeliveryOutbox).where(DigitalDeliveryOutbox.order_id == order_id)
    )
    return {
        "order_id": str(order_id),
        "delivery_status": outbox.status if outbox is not None else "manual_review",
        "attempts": outbox.attempts if outbox is not None else 0,
    }

