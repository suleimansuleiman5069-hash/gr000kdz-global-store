from fastapi import APIRouter
from pydantic import BaseModel

from app.modules.digital_factory.router import _DRAFTS  # early-phase shared store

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


@router.get("/catalog")
async def get_catalog() -> dict:
    published = [
        {
            "sku": d["sku"],
            "title": d["title"],
            "product_type": d["product_type"],
            "status": "published",
            "base_price_minor": d.get("base_price_minor"),
            "currency": "USD",
            "note": "Ready for sale after quality and rights gates. Payment integration required for checkout.",
        }
        for d in _DRAFTS.values()
        if d.get("status") == "published" and d.get("quality_passed") and d.get("rights_cleared")
    ]
    return {
        "products": published,
        "count": len(published),
        "suppliers_public": ["TOP_FLEXY", "MUCHENG", "YOUTOGAME", "G2BULK"],
        "inventory_model": "zero_inventory_or_digital",
        "payments_status": "disabled",
    }
