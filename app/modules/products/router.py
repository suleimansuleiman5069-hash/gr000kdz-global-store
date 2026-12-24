from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.models import Product

router = APIRouter(prefix="/products", tags=["products"])


class ProductCreate(BaseModel):
    sku: str
    name: str
    supplier_id: str


class ProductPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sku: str
    name: str
    category_id: UUID | None
    price_minor: int
    currency: str


@router.get("", response_model=list[ProductPublic])
async def list_products(
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: int = Query(default=24, ge=1, le=100),
) -> list[Product]:
    result = await session.execute(
        select(Product)
        .where(Product.status == "active")
        .order_by(Product.created_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


@router.get("/{sku}", response_model=ProductPublic)
async def get_product(
    sku: str,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Product:
    result = await session.execute(
        select(Product).where(Product.sku == sku, Product.status == "active")
    )
    product = result.scalar_one_or_none()
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


@router.post("", status_code=501)
async def create_product(payload: ProductCreate) -> None:
    # Product writes stay disabled until authenticated supplier/admin
    # authorization and durable inventory reservation are implemented.
    raise HTTPException(
        status_code=501,
        detail="Product creation is disabled until supplier authorization and inventory controls are implemented.",
    )
