from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/shipping", tags=["shipping"])


@router.post("/shipments")
async def create_shipment() -> None:
    raise HTTPException(
        status_code=501,
        detail="Shipping integration is not implemented.",
    )
