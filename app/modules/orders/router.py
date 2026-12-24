from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from app.core.auth import Principal, require_roles

router = APIRouter(prefix="/orders", tags=["orders"])


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str
    product_sku: str
    destination_country: str


@router.post("", status_code=201)
async def create_order(
    payload: OrderCreate,
    principal: Principal = Depends(require_roles("customer")),
) -> dict[str, str]:
    if len(payload.destination_country) != 2:
        raise ValueError("destination_country must use ISO 3166-1 alpha-2 format")
    return {
        "status": "pending_supplier_acceptance",
        "inventory_model": "zero_inventory",
        "customer_id": principal.subject,
        "idempotency_key": payload.idempotency_key,
    }
