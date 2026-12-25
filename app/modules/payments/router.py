from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.config import settings

router = APIRouter(prefix="/payments", tags=["payments"])


class CheckoutRequest(BaseModel):
    order_public_id: str = Field(min_length=3, max_length=64)
    amount_minor: int = Field(ge=1)
    currency: str = Field(default="USD", min_length=3, max_length=3)


@router.post("/checkout")
async def create_checkout(payload: CheckoutRequest | None = None) -> None:
    # Hard gate: payments require explicit production secrets + authorization.
    if not settings.nowpayments_api_key:
        raise HTTPException(
            status_code=501,
            detail=(
                "Payment integration is not activated. "
                "NOWPayments (or equivalent) must be configured and authorized separately."
            ),
        )
    raise HTTPException(
        status_code=501,
        detail="Payment provider is configured but live checkout is not yet enabled in this build.",
    )


@router.post("/webhooks/nowpayments")
async def nowpayments_ipn(request: Request) -> dict[str, str]:
    """IPN endpoint placeholder — signature verification required before any state change."""
    if not settings.nowpayments_ipn_secret:
        raise HTTPException(status_code=501, detail="IPN secret not configured")
    # TODO: verify signature, load payment by provider id, update status, post ledger entries
    return {"status": "accepted_but_not_processed"}


@router.post("/refunds")
async def create_refund() -> None:
    raise HTTPException(
        status_code=501,
        detail="Refunds require authorized payment provider + Order Guardian workflow.",
    )
