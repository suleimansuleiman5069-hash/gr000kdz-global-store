from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/orders", tags=["orders"])


class OrderCreate(BaseModel):
    idempotency_key: str
    product_sku: str
    supplier_id: str
    destination_country: str


@router.post("", status_code=201)
async def create_order(payload: OrderCreate) -> None:
    # Do not acknowledge or create an order until persistence, idempotency,
    # verified payment state, and supplier-fulfillment gating are implemented.
    raise HTTPException(
        status_code=501,
        detail="Order creation is disabled until durable idempotency and payment verification are implemented.",
    )
