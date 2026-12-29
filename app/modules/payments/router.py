"""NOWPayments API endpoints. Checkout amounts are server-derived from orders."""
from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import PAYMENT_LEDGER_POSTING_IMPLEMENTED, settings
from app.core.database import get_session
from app.core.models import Order
from app.core.security import require_admin
from app.modules.integrations.models import IntegrationProvider, IntegrationTestRun
from app.modules.integrations.service import ProviderError, get_provider_secret
from app.modules.payments.service import create_invoice_for_order, process_nowpayments_ipn

router = APIRouter(prefix="/payments", tags=["payments"])


class CreateInvoiceRequest(BaseModel):
    order_id: UUID


def _provider_vault_ready() -> bool:
    key = settings.provider_secret_encryption_key
    if not key:
        return False
    try:
        Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        return False
    return True


@router.get("/status")
async def payment_status(
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    provider = await session.scalar(
        select(IntegrationProvider).where(
            IntegrationProvider.provider_code == "nowpayments",
            IntegrationProvider.environment == "production",
        )
    )
    provider_active = provider is not None and provider.status == "active"
    vault_ready = _provider_vault_ready()
    provider_credentials_ready = False
    latest_test = None
    if provider is not None:
        latest_test = await session.scalar(
            select(IntegrationTestRun)
            .where(IntegrationTestRun.provider_id == provider.id)
            .order_by(desc(IntegrationTestRun.created_at))
            .limit(1)
        )
        if vault_ready:
            try:
                api_key = await get_provider_secret(
                    session, provider_id=provider.id, secret_name="API_KEY"
                )
                ipn_secret = await get_provider_secret(
                    session, provider_id=provider.id, secret_name="IPN_SECRET"
                )
                provider_credentials_ready = bool(api_key and ipn_secret)
            except ProviderError:
                provider_credentials_ready = False
    engine_ready = bool(PAYMENT_LEDGER_POSTING_IMPLEMENTED and vault_ready)
    live_collection_authorized = bool(
        provider_active
        and provider_credentials_ready
        and provider is not None
        and provider.environment == "production"
        and latest_test is not None
        and latest_test.status == "passed"
    )
    payments_enabled = bool(settings.payments_enabled)
    checkout_ready = bool(
        engine_ready
        and provider_active
        and provider_credentials_ready
        and payments_enabled
        and live_collection_authorized
    )
    return {
        "status": "ready" if checkout_ready else "disabled",
        "provider": "nowpayments",
        "engine_ready": engine_ready,
        "provider_active": provider_active,
        "provider_credentials_ready": provider_credentials_ready,
        "payments_enabled": payments_enabled,
        "live_collection_authorized": live_collection_authorized,
        "checkout": "available" if checkout_ready else "disabled",
        "verification": "sorted_json_hmac_sha512_exact_amount_currency",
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
