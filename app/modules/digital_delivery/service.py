"""Durable Telegram delivery for original, verified digital products.

No supplier integration is used. Files are read only from the repository's
allow-listed digital asset directory and sent only after verified settlement.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BufferedInputFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.ledger_service import LedgerAccountNotFound, LedgerIdempotencyConflict
from app.core.models import AuditEvent, DigitalAsset, DigitalDeliveryOutbox, Order, Product
from app.core.order_guardian import OrderStatus, validate_order_transition
from app.modules.payments.ledger import post_fulfillment_revenue

logger = logging.getLogger(__name__)
_ASSET_PREFIX = "app/assets/digital/"
_MAX_DELIVERY_ATTEMPTS = 10


def _asset_path(storage_path: str) -> Path:
    if not storage_path.startswith(_ASSET_PREFIX) or ".." in Path(storage_path).parts:
        raise ValueError("Digital asset path is outside the approved directory")
    repository_root = Path(__file__).resolve().parents[3]
    candidate = (repository_root / storage_path).resolve()
    if repository_root.resolve() not in candidate.parents:
        raise ValueError("Digital asset path escapes the application directory")
    return candidate


async def enqueue_digital_delivery(
    session: AsyncSession,
    *,
    order: Order,
    product: Product,
) -> bool:
    if not settings.digital_delivery_enabled:
        return False
    metadata = product.product_metadata or {}
    if metadata.get("fulfillment_mode") != "internal_digital":
        return False
    order_metadata = order.order_metadata or {}
    if not order_metadata.get("ledger_capture_transaction_id"):
        session.add(AuditEvent(
            actor_id="accounting",
            action="ledger.capture_missing_delivery_blocked",
            resource_type="order",
            resource_id=str(order.id),
            event_metadata={"reason": "verified_payment_has_no_capture_journal"},
        ))
        return False
    asset = await session.scalar(
        select(DigitalAsset).where(DigitalAsset.product_id == product.id)
    )
    if (
        asset is None
        or not asset.quality_passed
        or not asset.rights_cleared
        or not asset.storage_path
    ):
        session.add(AuditEvent(
            actor_id="digital_delivery",
            action="digital_delivery.asset_gate_failed",
            resource_type="order",
            resource_id=str(order.id),
            event_metadata={"reason": "asset_not_verified"},
        ))
        return False
    try:
        asset_path = _asset_path(asset.storage_path)
    except ValueError:
        return False
    if not asset_path.is_file():
        session.add(AuditEvent(
            actor_id="digital_delivery",
            action="digital_delivery.asset_gate_failed",
            resource_type="order",
            resource_id=str(order.id),
            event_metadata={"reason": "asset_file_missing"},
        ))
        return False
    asset_bytes = await asyncio.to_thread(asset_path.read_bytes)
    computed_hash = hashlib.sha256(asset_bytes).hexdigest()
    if asset.content_hash and not hmac.compare_digest(asset.content_hash, computed_hash):
        session.add(AuditEvent(
            actor_id="digital_delivery",
            action="digital_delivery.asset_gate_failed",
            resource_type="order",
            resource_id=str(order.id),
            event_metadata={"reason": "asset_hash_mismatch"},
        ))
        return False
    asset.content_hash = computed_hash

    existing = await session.scalar(
        select(DigitalDeliveryOutbox).where(
            DigitalDeliveryOutbox.order_id == order.id
        ).with_for_update()
    )
    if existing is not None:
        return True
    if order.status != OrderStatus.PAYMENT_CONFIRMED.value:
        return False

    previous_status = order.status
    order.status = validate_order_transition(
        order.status,
        OrderStatus.DIGITAL_DELIVERY_PENDING,
        digital_delivery_authorized=True,
    ).value
    session.add(DigitalDeliveryOutbox(
        id=uuid4(),
        order_id=order.id,
        telegram_id=order.telegram_id,
        status="pending",
        attempts=0,
    ))
    session.add(AuditEvent(
        actor_id="order_guardian",
        action="order.state.transitioned",
        resource_type="order",
        resource_id=str(order.id),
        event_metadata={
            "from_status": previous_status,
            "to_status": order.status,
            "sequence": 4,
            "evidence": "verified_internal_digital_asset",
        },
    ))
    session.add(AuditEvent(
        actor_id="digital_delivery",
        action="digital_delivery.queued",
        resource_type="order",
        resource_id=str(order.id),
        event_metadata={"asset_type": asset.asset_type},
    ))
    await session.flush()
    return True


async def deliver_pending_digital_order(
    session: AsyncSession,
    *,
    order_id: UUID,
) -> bool:
    if not settings.digital_delivery_enabled:
        return False
    outbox = await session.scalar(
        select(DigitalDeliveryOutbox)
        .where(DigitalDeliveryOutbox.order_id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if outbox is None:
        return False
    if outbox.status == "sent":
        return True
    if outbox.status != "pending" or outbox.attempts >= _MAX_DELIVERY_ATTEMPTS:
        return False
    if not settings.telegram_bot_token:
        outbox.last_error = "telegram_bot_not_configured"
        await session.commit()
        return False

    order = await session.scalar(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    if (
        order is None
        or order.telegram_id != outbox.telegram_id
        or order.payment_status != "confirmed"
        or order.status != OrderStatus.DIGITAL_DELIVERY_PENDING.value
    ):
        outbox.status = "failed"
        outbox.last_error = "order_state_or_owner_mismatch"
        await session.commit()
        return False

    order_metadata = order.order_metadata or {}
    if not order_metadata.get("ledger_capture_transaction_id"):
        outbox.status = "failed"
        outbox.last_error = "ledger_capture_missing"
        session.add(AuditEvent(
            actor_id="accounting",
            action="ledger.capture_missing_delivery_blocked",
            resource_type="order",
            resource_id=str(order.id),
            event_metadata={"reason": "delivery_outbox_has_no_capture_journal"},
        ))
        await session.commit()
        return False

    product = await session.scalar(
        select(Product).where(Product.sku == order.product_sku)
    )
    if product is None:
        outbox.status = "failed"
        outbox.last_error = "product_missing"
        await session.commit()
        return False
    asset = await session.scalar(
        select(DigitalAsset).where(DigitalAsset.product_id == product.id)
    )
    if (
        asset is None
        or not asset.quality_passed
        or not asset.rights_cleared
        or not asset.storage_path
    ):
        outbox.status = "failed"
        outbox.last_error = "asset_not_verified"
        await session.commit()
        return False
    try:
        path = _asset_path(asset.storage_path)
        if not path.is_file():
            raise FileNotFoundError("approved_asset_file_missing")
        file_bytes = await asyncio.to_thread(path.read_bytes)
        computed_hash = hashlib.sha256(file_bytes).hexdigest()
        if asset.content_hash and not hmac.compare_digest(asset.content_hash, computed_hash):
            raise ValueError("digital_asset_hash_mismatch")
        asset.content_hash = computed_hash
    except (ValueError, OSError):
        outbox.status = "failed"
        outbox.last_error = "approved_asset_file_unavailable"
        await session.commit()
        return False

    outbox.attempts += 1
    outbox.status = "sending"
    outbox.last_error = None
    outbox.last_attempt_at = datetime.now(UTC)
    await session.commit()
    bot = Bot(token=settings.telegram_bot_token)
    try:
        await bot.send_document(
            chat_id=outbox.telegram_id,
            document=BufferedInputFile(
                file_bytes,
                filename=f"{product.sku}.md",
            ),
            caption=f"Your GR000KdZ digital order {str(order.id)[:8]} is ready.",
        )
    except TelegramAPIError as exc:
        logger.warning(
            "Digital delivery attempt failed for order %s (%s)",
            order.id,
            type(exc).__name__,
        )
        outbox.status = "failed"
        outbox.last_error = type(exc).__name__[:255]
        await session.commit()
        return False
    finally:
        await bot.session.close()

    try:
        revenue_journal = await post_fulfillment_revenue(
            session,
            order_id=order.id,
            amount_minor=order.amount_minor,
            currency=order.currency,
        )
    except (LedgerAccountNotFound, LedgerIdempotencyConflict, ValueError):
        outbox.status = "sent"
        outbox.last_error = "ledger_reconciliation_required"
        outbox.delivered_at = datetime.now(UTC)
        session.add(AuditEvent(
            actor_id="accounting",
            action="ledger.fulfillment_reconciliation_required",
            resource_type="order",
            resource_id=str(order.id),
            event_metadata={
                "delivery_confirmed": True,
                "amount_minor": order.amount_minor,
                "currency": order.currency,
                "ledger_posted": False,
            },
        ))
        await session.commit()
        return True

    previous_status = order.status
    order.status = validate_order_transition(
        order.status,
        OrderStatus.COMPLETED,
        completion_verified=True,
    ).value
    metadata = dict(order.order_metadata or {})
    metadata["ledger_revenue_transaction_id"] = revenue_journal["transaction_id"]
    order.order_metadata = metadata
    outbox.status = "sent"
    outbox.last_error = None
    outbox.delivered_at = datetime.now(UTC)
    session.add(AuditEvent(
        actor_id="digital_delivery",
        action="digital_delivery.sent",
        resource_type="order",
        resource_id=str(order.id),
        event_metadata={
            "asset_content_hash": asset.content_hash,
            "attempts": outbox.attempts,
            "ledger_transaction_id": revenue_journal["transaction_id"],
        },
    ))
    session.add(AuditEvent(
        actor_id="order_guardian",
        action="order.state.transitioned",
        resource_type="order",
        resource_id=str(order.id),
        event_metadata={
            "from_status": previous_status,
            "to_status": order.status,
            "sequence": 6,
            "evidence": "telegram_document_delivery_acknowledged",
        },
    ))
    await session.commit()
    return True


async def retry_pending_digital_deliveries(
    session: AsyncSession,
    *,
    limit: int = 20,
) -> dict[str, int]:
    order_ids = (await session.scalars(
        select(DigitalDeliveryOutbox.order_id)
        .where(
            DigitalDeliveryOutbox.status == "pending",
            DigitalDeliveryOutbox.attempts < _MAX_DELIVERY_ATTEMPTS,
        )
        .order_by(DigitalDeliveryOutbox.created_at.asc())
        .limit(max(1, min(limit, 100)))
    )).all()
    sent = 0
    failed = 0
    for order_id in order_ids:
        if await deliver_pending_digital_order(session, order_id=order_id):
            sent += 1
        else:
            failed += 1
    return {"checked": len(order_ids), "sent": sent, "pending_or_failed": failed}


async def reconcile_digital_delivery_ledger(
    session: AsyncSession, *, order_id: UUID
) -> dict[str, str]:
    order = await session.scalar(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    outbox = await session.scalar(
        select(DigitalDeliveryOutbox)
        .where(DigitalDeliveryOutbox.order_id == order_id)
        .with_for_update()
    )
    if order is None or outbox is None:
        raise ValueError("Order or delivery outbox was not found.")
    metadata = dict(order.order_metadata or {})
    if (
        not metadata.get("ledger_capture_transaction_id")
        or outbox.status != "sent"
        or outbox.last_error != "ledger_reconciliation_required"
        or order.status != OrderStatus.DIGITAL_DELIVERY_PENDING.value
    ):
        raise ValueError("Order is not eligible for fulfillment ledger reconciliation.")
    try:
        journal = await post_fulfillment_revenue(
            session,
            order_id=order.id,
            amount_minor=order.amount_minor,
            currency=order.currency,
        )
    except (LedgerAccountNotFound, LedgerIdempotencyConflict, ValueError):
        raise ValueError("Ledger journal could not be reconciled; inspect the finance and audit records.") from None
    previous_status = order.status
    order.status = validate_order_transition(
        order.status, OrderStatus.COMPLETED, completion_verified=True
    ).value
    metadata["ledger_revenue_transaction_id"] = journal["transaction_id"]
    order.order_metadata = metadata
    outbox.last_error = None
    session.add(AuditEvent(
        actor_id="accounting",
        action="ledger.fulfillment_reconciled",
        resource_type="order",
        resource_id=str(order.id),
        event_metadata={
            "previous_order_status": previous_status,
            "order_status": order.status,
            "ledger_transaction_id": journal["transaction_id"],
            "amount_minor": order.amount_minor,
            "currency": order.currency,
        },
    ))
    await session.commit()
    return {"order_status": order.status, "ledger_transaction_id": journal["transaction_id"]}
