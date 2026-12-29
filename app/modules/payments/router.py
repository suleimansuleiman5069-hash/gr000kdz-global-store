"""NOWPayments API endpoints. Checkout amounts are server-derived from orders."""
from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.models import Order
from app.core.security import require_admin
from app.modules.integrations.service import ProviderError, get_active_nowpayments_runtime
from app.modules.payments.service import create_invoice_for_order, process_nowpayments_ipn

router = APIRouter(prefix="/payments", tags=["payments"])


class CreateInvoiceRequest(BaseModel):
    order_id: UUID


@router.get("/status")
async def payment_status(
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    from app.core.config import settings

    try:
        runtime = await get_active_nowpayments_runtime(session)
    except ProviderError:
        runtime = None
    provider_ready = runtime is not None
    checkout_ready = settings.payments_ready and provider_ready
    return {
        "status": "ready" if checkout_ready else "disabled",
        "provider": "nowpayments",
        "engine_enabled": settings.payments_enabled,
        "production_provider_active": provider_ready,
        "checkout": "available" if checkout_ready else "disabled",
        "verification": "sorted_json_hmac_sha512",
    }


@router.post("/invoice", dependencies=[Depends(require_admin)])
async def create_invoice(
    payload: CreateInvoiceRequest,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    return await create_invoice_for_order(session, order_id=payload.order_id)


@router.get("/admin/refunds", dependencies=[Depends(require_admin)])
async def list_refund_reconciliation_queue(
    session: AsyncSession = Depends(get_session),
) -> list[dict[str, Any]]:
    """List provider-confirmed refunds whose reversing journals remain outstanding."""
    rows = (await session.scalars(
        select(Order)
        .where(
            Order.status == "REFUND_PENDING",
            Order.payment_status == "refunded",
        )
        .order_by(Order.created_at.asc(), Order.id.asc())
        .limit(100)
    )).all()
    return [
        {
            "order_id": str(order.id),
            "product_sku": order.product_sku,
            "amount_minor": order.amount_minor,
            "currency": order.currency,
            "provider": (order.order_metadata or {}).get("payment_provider"),
            "provider_payment_id": (order.order_metadata or {}).get("nowpayments_refund_payment_id"),
            "refund_reconciliation_required": (
                (order.order_metadata or {}).get("nowpayments_refund_reconciliation_required") is True
            ),
            "prior_capture_known": (
                (order.order_metadata or {}).get("nowpayments_refund_prior_capture_known") is True
            ),
            "created_at": order.created_at.isoformat() if order.created_at else None,
        }
        for order in rows
        if (order.order_metadata or {}).get("nowpayments_refund_reconciliation_required") is True
    ]


@router.post("/ipn")
async def nowpayments_ipn(
    request: Request,
    session: AsyncSession = Depends(get_session),
    x_nowpayments_sig: str | None = Header(default=None, alias="x-nowpayments-sig"),
) -> dict[str, str]:
    try:
        payload = await request.json()
    except (json.JSONDecodeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid JSON") from None
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Invalid IPN payload")
    return await process_nowpayments_ipn(
        session, payload=payload, signature=x_nowpayments_sig
    )
