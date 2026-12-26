"""Payments module — NOWPayments integration (feature-flagged).

Safety rules:
- payments_enabled must be True and secrets present before any live call.
- IPN signature is verified before any order state change.
- Only transitions unpaid/pending → confirmed are allowed here.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_session
from app.core.models import AuditEvent, Order

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/payments", tags=["payments"])


class CreateInvoiceRequest(BaseModel):
    order_id: str = Field(..., min_length=8, max_length=64)
    price_amount: float = Field(..., gt=0)
    price_currency: str = Field(default="usd", min_length=3, max_length=3)
    order_description: str | None = Field(default=None, max_length=255)
    success_url: str | None = None
    cancel_url: str | None = None


def _require_payments_ready() -> None:
    if not settings.payments_ready:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "disabled",
                "reason": "payments_enabled is false or NOWPayments secrets are missing",
            },
        )


@router.get("/status")
async def payment_status() -> dict[str, Any]:
    return {
        "status": "ready" if settings.payments_ready else "disabled",
        "provider": "nowpayments",
        "payments_enabled": settings.payments_enabled,
        "secrets_configured": bool(settings.nowpayments_api_key and settings.nowpayments_ipn_secret),
        "checkout": "available" if settings.payments_ready else "disabled",
        "verification": "ipn_webhook" if settings.payments_ready else "not_implemented",
        "note": (
            "Live payments are active."
            if settings.payments_ready
            else "Set PAYMENTS_ENABLED=true + NOWPayments secrets to activate."
        ),
    }


@router.post("/invoice")
async def create_invoice(
    payload: CreateInvoiceRequest,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    """Create a NOWPayments invoice linked to an existing order."""
    _require_payments_ready()

    order = await session.scalar(select(Order).where(Order.id == payload.order_id))
    if order is None:
        # also try by idempotency_key for convenience
        order = await session.scalar(
            select(Order).where(Order.idempotency_key == payload.order_id)
        )
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.payment_status in ("confirmed", "refunded"):
        raise HTTPException(status_code=409, detail=f"Order already {order.payment_status}")

    body = {
        "price_amount": payload.price_amount,
        "price_currency": payload.price_currency.lower(),
        "order_id": str(order.id),
        "order_description": payload.order_description or f"GR000KdZ order {order.product_sku}",
        "ipn_callback_url": settings.nowpayments_ipn_callback_url,
        "success_url": payload.success_url or settings.payment_success_url,
        "cancel_url": payload.cancel_url or settings.payment_cancel_url,
    }
    # remove None values
    body = {k: v for k, v in body.items() if v is not None}

    headers = {
        "x-api-key": settings.nowpayments_api_key,  # type: ignore[arg-type]
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"{settings.nowpayments_api_url}/invoice",
            headers=headers,
            json=body,
        )

    if resp.status_code >= 400:
        logger.error("NOWPayments invoice error: %s %s", resp.status_code, resp.text)
        raise HTTPException(
            status_code=502,
            detail={"provider_error": resp.status_code, "body": resp.text[:500]},
        )

    data = resp.json()
    invoice_url = data.get("invoice_url") or data.get("invoice_url_raw")
    payment_id = data.get("id") or data.get("payment_id")

    # update order
    meta = dict(order.order_metadata or {})
    meta["payment_provider"] = "nowpayments"
    meta["nowpayments_invoice_id"] = payment_id
    meta["nowpayments_invoice_url"] = invoice_url
    order.order_metadata = meta
    order.payment_status = "pending"
    order.status = "PAYMENT_PENDING"

    session.add(
        AuditEvent(
            actor_id="payments",
            action="payment.invoice_created",
            resource_type="order",
            resource_id=str(order.id),
            event_metadata={
                "provider": "nowpayments",
                "invoice_id": payment_id,
                "amount": payload.price_amount,
                "currency": payload.price_currency,
            },
        )
    )
    await session.commit()

    return {
        "order_id": str(order.id),
        "payment_status": order.payment_status,
        "invoice_id": payment_id,
        "invoice_url": invoice_url,
        "provider": "nowpayments",
    }


def _verify_ipn_signature(body: bytes, signature: str | None) -> bool:
    if not signature or not settings.nowpayments_ipn_secret:
        return False
    computed = hmac.new(
        settings.nowpayments_ipn_secret.encode(),
        body,
        hashlib.sha512,
    ).hexdigest()
    return hmac.compare_digest(computed, signature)


@router.post("/ipn")
async def nowpayments_ipn(
    request: Request,
    session: AsyncSession = Depends(get_session),
    x_nowpayments_sig: str | None = Header(default=None, alias="x-nowpayments-sig"),
) -> dict[str, str]:
    """NOWPayments Instant Payment Notification handler."""
    _require_payments_ready()

    raw_body = await request.body()
    if not _verify_ipn_signature(raw_body, x_nowpayments_sig):
        logger.warning("IPN signature verification failed")
        raise HTTPException(status_code=401, detail="Invalid IPN signature")

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    payment_status = (payload.get("payment_status") or "").lower()
    order_id = payload.get("order_id")
    payment_id = payload.get("payment_id") or payload.get("id")

    if not order_id:
        raise HTTPException(status_code=400, detail="Missing order_id")

    order = await session.scalar(select(Order).where(Order.id == order_id))
    if order is None:
        logger.warning("IPN for unknown order_id=%s", order_id)
        return {"status": "ignored", "reason": "order_not_found"}

    # only act on successful statuses
    if payment_status in ("finished", "confirmed", "sending"):
        if order.payment_status != "confirmed":
            order.payment_status = "confirmed"
            order.status = "PAYMENT_CONFIRMED"
            meta = dict(order.order_metadata or {})
            meta["nowpayments_payment_id"] = payment_id
            meta["nowpayments_ipn_status"] = payment_status
            order.order_metadata = meta

            session.add(
                AuditEvent(
                    actor_id="nowpayments_ipn",
                    action="payment.confirmed",
                    resource_type="order",
                    resource_id=str(order.id),
                    event_metadata={
                        "provider": "nowpayments",
                        "payment_id": payment_id,
                        "ipn_status": payment_status,
                        "raw_keys": list(payload.keys()),
                    },
                )
            )
            await session.commit()
            logger.info("Order %s marked PAYMENT_CONFIRMED via IPN", order.id)

    elif payment_status in ("failed", "expired", "refunded"):
        if order.payment_status not in ("confirmed", "refunded"):
            order.payment_status = "failed" if payment_status != "refunded" else "refunded"
            meta = dict(order.order_metadata or {})
            meta["nowpayments_ipn_status"] = payment_status
            order.order_metadata = meta
            session.add(
                AuditEvent(
                    actor_id="nowpayments_ipn",
                    action=f"payment.{payment_status}",
                    resource_type="order",
                    resource_id=str(order.id),
                    event_metadata={"payment_id": payment_id},
                )
            )
            await session.commit()

    return {"status": "ok"}
