from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/payments", tags=["payments"])


@router.post("/checkout")
async def create_checkout() -> None:
    raise HTTPException(
        status_code=501,
        detail="Payment integration is not implemented. It must be separately authorized.",
    )
