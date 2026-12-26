"""NOWPayments API endpoints. Checkout amounts are server-derived from orders."""
from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.security import require_admin
from app.modules.payments.service import create_invoice_for_order, process_nowpayments_ipn

router = APIRouter(prefix="/payments", tags=["payments"])


class CreateInvoiceRequest(BaseModel):
    order_id: UUID


@router.get("/status")
async def payment_status() -> dict[str, Any]:
    from app.core.config import settings

    return {
        "status": "ready" if settings.payments_ready else "disabled",
        "provider": "nowpayments",
        "payments_enabled": settings.payments_enabled,
        "secrets_configured": bool(
            settings.nowpayments_api_key and settings.nowpayments_ipn_secret
        ),
        "callback_configured": bool(settings.nowpayments_ipn_callback_url),
        "checkout": "available" if settings.payments_ready else "disabled",
        "verification": "sorted_json_hmac_sha512",
    }


@router.post("/invoice", dependencies=[Depends(require_admin)])
async def create_invoice(
    payload: CreateInvoiceRequest,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    return await create_invoice_for_order(session, order_id=payload.order_id)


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
