from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.models import Product
from app.core.security import require_admin
from app.modules.products.service import (
    customer_product_view,
    list_customer_products,
    normalize_country_code,
)

router = APIRouter(prefix="/products", tags=["products"])


class ProductCreate(BaseModel):
    sku: str = Field(min_length=3, max_length=64)
    title: str = Field(min_length=3, max_length=255)
    description: str | None = None
    product_type: str = Field(pattern="^(digital|physical|service|course|script)$")
    base_price_minor: int = Field(ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)


def _product_view(product: Product) -> dict:
    return customer_product_view(product)


@router.post("", status_code=201, dependencies=[Depends(require_admin)])
async def create_product(payload: ProductCreate, session: AsyncSession = Depends(get_session)) -> dict:
    existing = await session.scalar(select(Product).where(Product.sku == payload.sku))
    if existing:
        raise HTTPException(status_code=409, detail="SKU already exists")
    product = Product(
        sku=payload.sku, title=payload.title, description=payload.description,
        product_type=payload.product_type, status="draft",
        base_price_minor=payload.base_price_minor, currency=payload.currency.upper(),
    )
    session.add(product)
    await session.commit()
    await session.refresh(product)
    return _product_view(product)


@router.get("/catalog")
async def get_catalog(
    destination_country: str | None = Query(default=None, min_length=2, max_length=2, pattern="^[A-Za-z]{2}$"),
    session: AsyncSession = Depends(get_session),
) -> dict:
    try:
        country = normalize_country_code(destination_country)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    products = await list_customer_products(session, destination_country=country)
    return {
        "products": [_product_view(product) for product in products],
        "count": len(products),
        "destination_country": country,
        "availability_policy": "verified_only",
        "inventory_model": "zero_inventory_or_digital",
        "payments_status": "disabled",
        "checkout_enabled": False,
    }


@router.get("/{sku}")
async def get_product(
    sku: str,
    destination_country: str | None = Query(default=None, min_length=2, max_length=2, pattern="^[A-Za-z]{2}$"),
    session: AsyncSession = Depends(get_session),
) -> dict:
    from app.modules.products.service import get_customer_product_by_sku

    try:
        country = normalize_country_code(destination_country)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    product = await get_customer_product_by_sku(session, sku, country)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found or not available for this destination")
    return _product_view(product)
