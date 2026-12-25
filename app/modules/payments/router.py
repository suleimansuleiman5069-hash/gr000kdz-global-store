from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/payments", tags=["payments"])


@router.get("/status")
async def payment_status() -> dict:
    """Current payment integration status. No live charges without explicit authorization."""
    return {
        "status": "disabled",
        "detail": "Payment integration requires separate authorization of a provider (NOWPayments, Stripe, or equivalent).",
        "checkout": "501",
        "verification": "not_implemented",
        "note": "Do not treat any unpaid or simulated order as revenue.",
    }


@router.post("/checkout")
async def create_checkout() -> None:
    raise HTTPException(
        status_code=501,
        detail="Payment integration is not implemented. It must be separately authorized before any charge or invoice is created.",
    )
