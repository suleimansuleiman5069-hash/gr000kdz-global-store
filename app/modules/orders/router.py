from uuid import uuid4

from fastapi import APIRouter, Header
from pydantic import BaseModel, Field

from app.core.models import OrderStatus

router = APIRouter(prefix="/orders", tags=["orders"])


class OrderCreate(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=255)
    product_sku: str = Field(min_length=1, max_length=64)
    supplier_id: str | None = Field(default=None, max_length=64)
    destination_country: str = Field(min_length=2, max_length=2)
    sell_price_minor: int | None = Field(default=None, ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)


class OrderResponse(BaseModel):
    order_id: str
    public_id: str
    status: str
    inventory_model: str = "zero_inventory"
    supplier_id: str | None
    product_sku: str
    destination_country: str
    idempotency_key: str


@router.post("", status_code=201, response_model=OrderResponse)
async def create_order(
    payload: OrderCreate,
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
) -> OrderResponse:
    country = payload.destination_country.upper()
    if len(country) != 2 or not country.isalpha():
        raise ValueError("destination_country must use ISO 3166-1 alpha-2 format")

    key = idempotency_key_header or payload.idempotency_key
    public_id = f"ORD-{uuid4().hex[:10].upper()}"

    # Persistence + real supplier matching + payment intent will be wired next.
    # This endpoint remains intentionally non-destructive and non-payment-activating.
    return OrderResponse(
        order_id=str(uuid4()),
        public_id=public_id,
        status=OrderStatus.PENDING_SUPPLIER,
        supplier_id=payload.supplier_id,
        product_sku=payload.product_sku,
        destination_country=country,
        idempotency_key=key,
    )


@router.get("/{public_id}")
async def get_order(public_id: str) -> dict:
    # Stub until DB-backed lookup is enabled
    return {
        "public_id": public_id,
        "status": "not_found_or_not_persisted",
        "detail": "Order lookup will be available after persistence layer activation.",
    }
