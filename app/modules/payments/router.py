from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/payments", tags=["payments"])


@router.get("/status")
async def payment_status() -> dict:
    return {
        "status": "disabled",
        "provider_selection": "deferred_by_owner",
        "checkout": "disabled",
        "verification": "not_implemented",
        "invoice_creation": "disabled",
        "note": "No payment, invoice, or revenue is recorded until a provider is separately approved and verified.",
    }


@router.post("/checkout")
async def create_checkout() -> None:
    raise HTTPException(
        status_code=501,
        detail="Checkout is disabled while payment-provider selection is deferred.",
    )
