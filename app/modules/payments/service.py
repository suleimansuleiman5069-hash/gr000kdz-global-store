"""NOWPayments invoice creation and verified IPN processing.

Customer amounts are always derived from the persisted order. Provider callbacks
are authenticated using NOWPayments' recursively sorted JSON HMAC-SHA512 format.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.ledger_service import LedgerAccountNotFound, LedgerIdempotencyConflict
from app.core.models import AuditEvent, Order, Product
from app.core.order_guardian import OrderStatus, validate_order_transition
from app.modules.integrations.service import ProviderError, get_active_nowpayments_runtime
from app.modules.payments.ledger import post_payment_capture, post_payment_refund

logger = logging.getLogger(__name__)


def _sort_nested(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _sort_nested(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [_sort_nested(item) for item in value]
    return value


def nowpayments_signature(payload: dict[str, Any], ipn_secret: str | None = None) -> str:
    secret = ipn_secret or settings.nowpayments_ipn_secret
    if not secret:
        return ""
    canonical = json.dumps(
        _sort_nested(payload),
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hmac.new(
        secret.strip().encode("utf-8"),
        canonical.encode("utf-8"),
        hashlib.sha512,
    ).hexdigest()


def verify_nowpayments_signature(
    payload: dict[str, Any], signature: str | None, ipn_secret: str | None = None
) -> bool:
    secret = ipn_secret or settings.nowpayments_ipn_secret
    if not signature or not secret:
        return False
    expected = nowpayments_signature(payload, secret)
    return hmac.compare_digest(expected, signature.strip().lower())


def _require_payment_configuration(runtime: dict[str, Any]) -> None:
    if not settings.payments_ready:
        raise HTTPException(status_code=503, detail="Payment service is not enabled or ledger capture is not ready")
    api_url = urlparse(runtime.get("api_base_url", ""))
    if (
        api_url.scheme != "https"
        or api_url.hostname not in {"api.nowpayments.io", "api-sandbox.nowpayments.io"}
        or api_url.username
        or api_url.password
        or api_url.query
        or api_url.fragment
    ):
        raise HTTPException(status_code=503, detail="NOWPayments API endpoint is not trusted")
    callback = urlparse(runtime.get("ipn_callback_url") or "")
    if callback.scheme != "https" or not callback.hostname or callback.username or callback.password:
        raise HTTPException(status_code=503, detail="A public HTTPS IPN callback URL is required")
    if not runtime.get("api_key") or not runtime.get("ipn_secret"):
        raise HTTPException(status_code=503, detail="NOWPayments credentials are not configured")
    for redirect_url in (runtime.get("payment_success_url"), runtime.get("payment_cancel_url")):
        if redirect_url:
            parsed = urlparse(redirect_url)
            if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
                raise HTTPException(status_code=503, detail="Payment redirect URLs must use HTTPS")


async def create_invoice_for_order(
    session: AsyncSession,
    *,
    order_id: UUID,
    telegram_id: int | None = None,
) -> dict[str, Any]:
    """Create at most one locally recorded invoice for an order.

    The row lock serializes concurrent attempts. A prior 'creating' state is
    deliberately not retried automatically: a timed-out provider response is
    ambiguous and must be reconciled before another invoice can be requested.
    """
    try:
        runtime = await get_active_nowpayments_runtime(session)
    except ProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    if runtime is None and settings.nowpayments_api_key and settings.nowpayments_ipn_secret:
        runtime = {
            "api_base_url": settings.nowpayments_api_url,
            "api_key": settings.nowpayments_api_key,
            "ipn_secret": settings.nowpayments_ipn_secret,
            "ipn_callback_url": settings.nowpayments_ipn_callback_url,
            "payment_success_url": settings.payment_success_url,
            "payment_cancel_url": settings.payment_cancel_url,
        }
    if runtime is None:
        raise HTTPException(status_code=503, detail="No active NOWPayments provider is configured")
    _require_payment_configuration(runtime)
    order_query = select(Order).where(Order.id == order_id).with_for_update()
    if telegram_id is not None:
        order_query = order_query.where(Order.telegram_id == telegram_id)
    order = await session.scalar(order_query)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    metadata = dict(order.order_metadata or {})
    if order.payment_status in ("confirmed", "refunded", "failed"):
        raise HTTPException(status_code=409, detail="Order is not payable")
    existing_url = metadata.get("nowpayments_invoice_url")
    if existing_url:
        return {
            "order_id": str(order.id),
            "invoice_id": metadata.get("nowpayments_invoice_id"),
            "invoice_url": existing_url,
            "payment_status": order.payment_status,
            "reused": True,
        }
    if order.currency != "USD" or order.amount_minor <= 0:
        raise HTTPException(status_code=409, detail="Order price is not eligible for checkout")
    if metadata.get("invoice_creation_state") in ("creating", "unknown"):
        raise HTTPException(
            status_code=409,
            detail="Invoice creation requires reconciliation; duplicate creation is blocked",
        )

    metadata["invoice_creation_state"] = "creating"
    metadata["payment_provider"] = "nowpayments"
    order.order_metadata = metadata
    await session.commit()

    amount = Decimal(order.amount_minor) / Decimal(100)
    body = {
        "price_amount": float(amount),
        "price_currency": order.currency.lower(),
        "order_id": str(order.id),
        "order_description": f"GR000KdZ order {order.product_sku}",
        "ipn_callback_url": runtime["ipn_callback_url"],
    }
    if runtime.get("payment_success_url"):
        body["success_url"] = runtime["payment_success_url"]
    if runtime.get("payment_cancel_url"):
        body["cancel_url"] = runtime["payment_cancel_url"]

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{runtime['api_base_url'].rstrip('/')}/invoice",
                headers={
                    "x-api-key": runtime["api_key"],
                    "Content-Type": "application/json",
                },
                json=body,
            )
            response.raise_for_status()
            data = response.json()
        invoice_url = data.get("invoice_url") or data.get("invoice_url_raw")
        invoice_id = data.get("id") or data.get("invoice_id")
        if not isinstance(invoice_url, str):
            raise TypeError("Provider returned no invoice URL")
        parsed_invoice_url = urlparse(invoice_url)
        trusted_invoice_host = (
            parsed_invoice_url.hostname == "nowpayments.io"
            or parsed_invoice_url.hostname == "nowpayments.com"
            or (parsed_invoice_url.hostname or "").endswith(".nowpayments.io")
            or (parsed_invoice_url.hostname or "").endswith(".nowpayments.com")
        )
        if (
            parsed_invoice_url.scheme != "https"
            or not trusted_invoice_host
            or parsed_invoice_url.username
            or parsed_invoice_url.password
        ):
            raise ValueError("Provider returned an untrusted invoice URL")
        if not invoice_id:
            raise ValueError("Provider returned no invoice identifier")
    except (httpx.HTTPError, ValueError, TypeError):
        logger.exception("NOWPayments invoice creation failed for order %s", order.id)
        # Network errors may happen after provider-side creation. Keep a
        # fail-closed unknown state to prevent duplicate invoices.
        current = await session.scalar(select(Order).where(Order.id == order_id).with_for_update())
        if current is not None:
            failed_meta = dict(current.order_metadata or {})
            failed_meta["invoice_creation_state"] = "unknown"
            current.order_metadata = failed_meta
            await session.commit()
        raise HTTPException(
            status_code=502,
            detail="Invoice creation could not be confirmed; reconciliation is required",
        ) from None

    current = await session.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if current is None:
        raise HTTPException(status_code=404, detail="Order not found")
    saved = dict(current.order_metadata or {})
    saved["invoice_creation_state"] = "ready"
    saved["nowpayments_invoice_id"] = str(invoice_id)
    saved["nowpayments_invoice_url"] = invoice_url
    current.order_metadata = saved
    current.payment_status = "pending"
    current.status = "PAYMENT_PENDING"
    session.add(AuditEvent(
        actor_id="payments",
        action="payment.invoice_created",
        resource_type="order",
        resource_id=str(current.id),
        event_metadata={
            "provider": "nowpayments",
            "invoice_id": str(invoice_id),
            "amount_minor": current.amount_minor,
            "currency": current.currency,
        },
    ))
    await session.commit()
    return {
        "order_id": str(current.id),
        "invoice_id": str(invoice_id),
        "invoice_url": invoice_url,
        "payment_status": current.payment_status,
        "reused": False,
    }


async def process_nowpayments_ipn(
    session: AsyncSession,
    *,
    payload: dict[str, Any],
    signature: str | None,
) -> dict[str, str]:
    try:
        runtime = await get_active_nowpayments_runtime(session)
    except ProviderError:
        raise HTTPException(status_code=503, detail="Active payment provider credentials are unavailable") from None
    ipn_secret = runtime["ipn_secret"] if runtime else settings.nowpayments_ipn_secret
    if not verify_nowpayments_signature(payload, signature, ipn_secret):
        raise HTTPException(status_code=401, detail="Invalid IPN signature")

    order_value = payload.get("order_id")
    payment_id = payload.get("payment_id") or payload.get("id")
    payment_status = str(payload.get("payment_status") or "").lower()
    if not order_value or not payment_id:
        raise HTTPException(status_code=400, detail="Missing order or payment reference")
    try:
        order_id = UUID(str(order_value))
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid order reference") from None

    order = await session.scalar(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    if order is None:
        return {"status": "ignored", "reason": "order_not_found"}

    metadata = dict(order.order_metadata or {})
    if metadata.get("invoice_creation_state") != "ready":
        raise HTTPException(status_code=409, detail="No confirmed invoice is recorded for this order")

    callback_invoice_id = payload.get("invoice_id")
    if callback_invoice_id and str(callback_invoice_id) != str(metadata.get("nowpayments_invoice_id")):
        raise HTTPException(status_code=409, detail="Invoice reference mismatch")

    try:
        callback_amount = Decimal(str(payload.get("price_amount")))
        expected_amount = Decimal(order.amount_minor) / Decimal(100)
    except (InvalidOperation, TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid payment amount") from None
    callback_currency = str(payload.get("price_currency") or "").upper()
    if callback_amount != expected_amount or callback_currency != order.currency:
        session.add(AuditEvent(
            actor_id="nowpayments_ipn",
            action="payment.amount_mismatch",
            resource_type="order",
            resource_id=str(order.id),
            event_metadata={
                "provider": "nowpayments",
                "payment_id": str(payment_id),
                "callback_currency": callback_currency,
                "expected_currency": order.currency,
                "amount_verified": False,
            },
        ))
        await session.commit()
        raise HTTPException(status_code=409, detail="Payment amount or currency mismatch")

    # A provider refund after capture is a new financial event, not a duplicate
    # payment callback. Record it for accounting reconciliation; do not mark the
    # order fully refunded until its reversing journal has been posted.
    if payment_status == "refunded":
        known_payment_id = metadata.get("nowpayments_payment_id")
        if known_payment_id and str(known_payment_id) != str(payment_id):
            raise HTTPException(status_code=409, detail="Refund payment reference mismatch")
        if (
            metadata.get("nowpayments_refund_reconciliation_required") is True
            or metadata.get("nowpayments_refund_completed") is True
        ):
            return {"status": "duplicate"}
        prior_capture_known = (
            order.payment_status == "confirmed" or metadata.get("payment_verified") is True
        )
        previous_status = order.status
        if prior_capture_known and order.status == OrderStatus.PAYMENT_CONFIRMED.value:
            try:
                ledger_refund = await post_payment_refund(
                    session,
                    order_id=order.id,
                    payment_id=str(payment_id),
                    amount_minor=order.amount_minor,
                    currency=order.currency,
                )
            except (LedgerAccountNotFound, LedgerIdempotencyConflict, ValueError):
                raise HTTPException(
                    status_code=503,
                    detail="Refund evidence is verified but the reversing ledger journal could not be posted",
                ) from None
            pending_status = validate_order_transition(
                order.status, OrderStatus.REFUND_PENDING, refund_authorized=True
            )
            refunded_status = validate_order_transition(
                pending_status, OrderStatus.REFUNDED, refund_authorized=True
            )
            order.status = refunded_status.value
            order.payment_status = "refunded"
            metadata["nowpayments_payment_id"] = str(payment_id)
            metadata["nowpayments_ipn_status"] = payment_status
            metadata["nowpayments_refund_payment_id"] = str(payment_id)
            metadata["nowpayments_refund_prior_capture_known"] = True
            metadata["nowpayments_refund_reconciliation_required"] = False
            metadata["nowpayments_refund_completed"] = True
            metadata["ledger_refund_transaction_id"] = ledger_refund["transaction_id"]
            order.order_metadata = metadata
            session.add(AuditEvent(
                actor_id="nowpayments_ipn",
                action="payment.refund.journal_posted",
                resource_type="order",
                resource_id=str(order.id),
                event_metadata={
                    "provider": "nowpayments",
                    "payment_id": str(payment_id),
                    "amount_minor": order.amount_minor,
                    "currency": order.currency,
                    "provider_refund_verified": True,
                    "reversing_journal_posted": True,
                    "ledger_transaction_id": ledger_refund["transaction_id"],
                    "previous_order_status": previous_status,
                    "order_status": refunded_status.value,
                },
            ))
            await session.commit()
            return {"status": "refunded"}
        try:
            next_status = validate_order_transition(
                order.status,
                OrderStatus.REFUND_PENDING,
                refund_authorized=True,
            )
        except (ValueError, PermissionError):
            raise HTTPException(status_code=409, detail="Order cannot accept provider refund evidence") from None
        order.status = next_status.value
        order.payment_status = "refunded"
        metadata["nowpayments_payment_id"] = str(payment_id)
        metadata["nowpayments_ipn_status"] = payment_status
        metadata["nowpayments_refund_reconciliation_required"] = True
        metadata["nowpayments_refund_completed"] = False
        metadata["nowpayments_refund_payment_id"] = str(payment_id)
        metadata["nowpayments_refund_prior_capture_known"] = prior_capture_known
        order.order_metadata = metadata
        session.add(AuditEvent(
            actor_id="nowpayments_ipn",
            action="payment.refund_reconciliation_required",
            resource_type="order",
            resource_id=str(order.id),
            event_metadata={
                "provider": "nowpayments",
                "payment_id": str(payment_id),
                "amount_minor": order.amount_minor,
                "currency": order.currency,
                "provider_refund_verified": True,
                "prior_capture_known": prior_capture_known,
                "reversing_journal_posted": False,
                "previous_order_status": previous_status,
                "order_status": next_status.value,
            },
        ))
        await session.commit()
        return {"status": "refund_reconciliation_required"}

    # Validate the full signed payment evidence before accepting an IPN retry.
    # Repeated callbacks must not re-run payment transitions or bypass amount checks.
    if metadata.get("nowpayments_payment_id"):
        if str(metadata["nowpayments_payment_id"]) != str(payment_id):
            raise HTTPException(status_code=409, detail="Conflicting payment reference for order")
        if payment_status == "finished":
            from app.modules.digital_delivery.service import deliver_pending_digital_order

            await deliver_pending_digital_order(session, order_id=order.id)
        return {"status": "duplicate"}

    if payment_status == "finished":
        try:
            ledger_capture = await post_payment_capture(
                session,
                order_id=order.id,
                payment_id=str(payment_id),
                amount_minor=order.amount_minor,
                currency=order.currency,
            )
        except (LedgerAccountNotFound, LedgerIdempotencyConflict, ValueError):
            raise HTTPException(
                status_code=503,
                detail="Verified payment could not be posted to the double-entry ledger",
            ) from None
        if order.status != OrderStatus.PAYMENT_CONFIRMED.value:
            try:
                next_status = validate_order_transition(
                    order.status,
                    OrderStatus.PAYMENT_CONFIRMED,
                    payment_verified=True,
                )
            except (ValueError, PermissionError):
                raise HTTPException(status_code=409, detail="Order cannot accept payment confirmation") from None
            previous_status = order.status
            order.status = next_status.value
            session.add(AuditEvent(
                actor_id="order_guardian",
                action="order.state.transitioned",
                resource_type="order",
                resource_id=str(order.id),
                event_metadata={
                    "from_status": previous_status,
                    "to_status": next_status.value,
                    "sequence": 3,
                    "evidence": "verified_nowpayments_finished_ipn",
                },
            ))
        order.payment_status = "confirmed"
        metadata["nowpayments_payment_id"] = str(payment_id)
        metadata["nowpayments_ipn_status"] = payment_status
        metadata["payment_verified"] = True
        metadata["ledger_capture_transaction_id"] = ledger_capture["transaction_id"]
        order.order_metadata = metadata
        session.add(AuditEvent(
            actor_id="nowpayments_ipn",
            action="payment.confirmed",
            resource_type="order",
            resource_id=str(order.id),
            event_metadata={
                "provider": "nowpayments",
                "payment_id": str(payment_id),
                "ipn_status": payment_status,
                "amount_verified": True,
                "currency_verified": True,
            },
        ))
        product = None
        product_metadata: dict[str, Any] = {}
        if order.telegram_id is not None:
            product = await session.scalar(
                select(Product).where(Product.sku == order.product_sku)
            )
            product_metadata = dict(product.product_metadata or {}) if product else {}
            from app.modules.loyalty.service import record_successful_purchase

            await record_successful_purchase(
                session,
                referred_telegram_id=order.telegram_id,
                order_id=order.id,
                wholesale=bool(product_metadata.get("wholesale_eligible", False)),
            )
        internal_digital = product_metadata.get("fulfillment_mode") == "internal_digital"
        if internal_digital:
            if order.telegram_id is None:
                raise HTTPException(status_code=409, detail="Digital delivery requires Telegram ownership")
            from app.modules.digital_delivery.service import enqueue_digital_delivery

            queued = await enqueue_digital_delivery(
                session, order=order, product=product
            )
            if not queued:
                session.add(AuditEvent(
                    actor_id="digital_delivery",
                    action="digital_delivery.manual_review_required",
                    resource_type="order",
                    resource_id=str(order.id),
                    event_metadata={"reason": "verified_asset_or_delivery_gate_failed"},
                ))
        await session.commit()
        if internal_digital and queued:
            from app.modules.digital_delivery.service import deliver_pending_digital_order

            await deliver_pending_digital_order(session, order_id=order.id)
        logger.info("NOWPayments verified payment for order %s", order.id)
        return {"status": "confirmed"}

    if payment_status in ("failed", "expired") and order.payment_status != "confirmed":
        if order.status == OrderStatus.PAYMENT_PENDING.value:
            previous_status = order.status
            order.status = validate_order_transition(
                order.status, OrderStatus.FAILED
            ).value
            session.add(AuditEvent(
                actor_id="order_guardian",
                action="order.state.transitioned",
                resource_type="order",
                resource_id=str(order.id),
                event_metadata={
                    "from_status": previous_status,
                    "to_status": OrderStatus.FAILED.value,
                    "sequence": 7,
                    "evidence": f"nowpayments_{payment_status}",
                },
            ))
        order.payment_status = "failed" if payment_status != "refunded" else "refunded"
        metadata["nowpayments_ipn_status"] = payment_status
        order.order_metadata = metadata
        session.add(AuditEvent(
            actor_id="nowpayments_ipn",
            action=f"payment.{payment_status}",
            resource_type="order",
            resource_id=str(order.id),
            event_metadata={"provider": "nowpayments", "payment_id": str(payment_id)},
        ))
        await session.commit()
        return {"status": payment_status}

    # waiting, confirming, sending, and partially_paid are not proof of final settlement.
    metadata["nowpayments_last_ipn_status"] = payment_status
    order.order_metadata = metadata
    await session.commit()
    return {"status": "pending"}
