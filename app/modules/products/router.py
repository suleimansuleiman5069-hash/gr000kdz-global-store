from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.auth import Principal, require_roles

router = APIRouter(prefix="/products", tags=["products"])


class ProductCreate(BaseModel):
    sku: str
    name: str
    supplier_id: str


@router.post("", status_code=201)
async def create_product(
    payload: ProductCreate,
    _: Principal = Depends(require_roles("admin", "operator")),
) -> dict[str, str]:
    return {
        "sku": payload.sku,
        "name": payload.name,
        "supplier_id": payload.supplier_id,
        "inventory_model": "zero_inventory",
        "status": "draft",
    }
