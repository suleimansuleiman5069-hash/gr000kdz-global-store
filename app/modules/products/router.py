from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/products", tags=["products"])


class ProductCreate(BaseModel):
    sku: str
    name: str
    supplier_id: str


@router.post("", status_code=201)
async def create_product(payload: ProductCreate) -> dict[str, str]:
    return {
        "sku": payload.sku,
        "name": payload.name,
        "supplier_id": payload.supplier_id,
        "inventory_model": "zero_inventory",
        "status": "draft",
    }
