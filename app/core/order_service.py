import hashlib
import json
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import AuditEvent, Order, OrderEvent


class OrderNotFound(LookupError):
    pass


class OrderTransitionConflict(ValueError):
    pass


class OrderIdempotencyConflict(ValueError):
    pass


def _storage_key(key: str) -> str:
    return "order.cancel:" + hashlib.sha256(key.encode("utf-8")).hexdigest()


def _request_hash(order_id: uuid.UUID, reason: str) -> str:
    payload = {"order_id": str(order_id), "reason": reason}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _event_view(event: OrderEvent) -> dict[str, Any]:
    return {
        "event_id": str(event.id),
        "order_id": str(event.order_id),
        "action": event.action,
        "from_status": event.from_status,
        "to_status": event.to_status,
        "reason": event.reason,
        "created_at": event.created_at.isoformat() if event.created_at else None,
    }


async def cancel_unpaid_order(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    idempotency_key: str,
    reason: str,
) -> dict[str, Any]:
    storage_key = _storage_key(idempotency_key)
    request_hash = _request_hash(order_id, reason)

    async with session.begin():
        order = await session.scalar(
            select(Order).where(Order.id == order_id).with_for_update()
        )
        if order is None:
            raise OrderNotFound("Order not found")

        existing = await session.scalar(
            select(OrderEvent).where(OrderEvent.idempotency_key == storage_key)
        )
        if existing is not None:
            if existing.request_hash != request_hash:
                raise OrderIdempotencyConflict(
                    "Idempotency-Key was already used with a different order action"
                )
            return _event_view(existing)

        if order.status != "pending_payment" or order.payment_status != "unpaid":
            raise OrderTransitionConflict(
                "Only unpaid orders in pending_payment can be cancelled"
            )

        event_id = uuid.uuid4()
        inserted = await session.execute(
            pg_insert(OrderEvent)
            .values(
                id=event_id,
                order_id=order.id,
                idempotency_key=storage_key,
                request_hash=request_hash,
                from_status=order.status,
                to_status="cancelled",
                action="order.cancelled",
                actor_id="admin_api",
                reason=reason,
                event_metadata={"payment_status": order.payment_status},
            )
            .on_conflict_do_nothing(index_elements=[OrderEvent.idempotency_key])
            .returning(OrderEvent.id)
        )
        created_event_id = inserted.scalar_one_or_none()

        if created_event_id is None:
            existing = await session.scalar(
                select(OrderEvent).where(OrderEvent.idempotency_key == storage_key)
            )
            if existing is None:
                raise RuntimeError("Order idempotency record disappeared during conflict resolution")
            if existing.request_hash != request_hash:
                raise OrderIdempotencyConflict(
                    "Idempotency-Key was already used with a different order action"
                )
            return _event_view(existing)

        order.status = "cancelled"
        session.add(
            AuditEvent(
                actor_id="admin_api",
                action="order.cancelled",
                resource_type="order",
                resource_id=str(order.id),
                event_metadata={
                    "from_status": "pending_payment",
                    "to_status": "cancelled",
                    "reason": reason,
                    "idempotency_key_sha256": hashlib.sha256(
                        idempotency_key.encode("utf-8")
                    ).hexdigest(),
                },
            )
        )
        await session.flush()
        event = await session.get(OrderEvent, created_event_id)
        if event is None:
            raise RuntimeError("Created order event could not be read back")
        return _event_view(event)
