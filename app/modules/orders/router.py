from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/orders", tags=["orders"])


class OrderCreate(BaseModel):
    idempotency_key: str
    product_sku: str
    supplier_id: str
    destination_country: str


@router.post("", status_code=201)
async def create_order(payload: OrderCreate) -> dict[str, str]:
    if len(payload.destination_country) != 2:
        raise ValueError("destination_country must use ISO 3166-1 alpha-2 format")
    return {
        "status": "pending_supplier_acceptance",
        "inventory_model": "zero_inventory",
        "supplier_id": payload.supplier_id,
        "idempotency_key": payload.idempotency_key,
    }
