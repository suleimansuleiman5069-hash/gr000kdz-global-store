from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.models import Product
from app.core.security import require_admin

router = APIRouter(prefix="/products", tags=["products"])


class ProductCreate(BaseModel):
    sku: str = Field(min_length=3, max_length=64)
    title: str = Field(min_length=3, max_length=255)
    description: str | None = None
    product_type: str = Field(pattern="^(digital|physical|service|course|script)$")
    base_price_minor: int = Field(ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)


def _product_view(product: Product) -> dict:
    return {
        "id": str(product.id), "sku": product.sku, "title": product.title,
        "description": product.description, "product_type": product.product_type,
        "status": product.status, "base_price_minor": product.base_price_minor,
        "currency": product.currency,
    }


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
async def get_catalog(session: AsyncSession = Depends(get_session)) -> dict:
    result = await session.scalars(
        select(Product).where(Product.status == "published").order_by(Product.title.asc())
    )
    products = [_product_view(product) for product in result.all()]
    return {
        "products": products, "count": len(products),
        "inventory_model": "zero_inventory_or_digital",
        "payments_status": "disabled", "checkout_enabled": False,
    }


@router.get("/{sku}")
async def get_product(sku: str, session: AsyncSession = Depends(get_session)) -> dict:
    product = await session.scalar(
        select(Product).where(Product.sku == sku, Product.status == "published")
    )
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return _product_view(product)
