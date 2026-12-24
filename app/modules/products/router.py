from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/products", tags=["products"])


class ProductCreate(BaseModel):
    sku: str
    name: str
    supplier_id: str


@router.post("", status_code=201)
async def create_product(payload: ProductCreate) -> None:
    # A successful response would falsely imply durable product creation.
    raise HTTPException(
        status_code=501,
        detail="Product creation is disabled until durable persistence and supplier authorization are implemented.",
    )
