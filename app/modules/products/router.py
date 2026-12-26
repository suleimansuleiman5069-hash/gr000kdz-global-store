from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_session
from app.core.models import AuditEvent, Product
from app.core.security import require_admin
from app.modules.products.service import (
    customer_product_view,
    get_customer_product_by_sku,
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


class ProductAvailabilityUpdate(BaseModel):
    availability_verified: bool
    availability_scope: Literal["worldwide", "countries"]
    available_countries: list[str] = Field(default_factory=list, max_length=250)
    excluded_countries: list[str] = Field(default_factory=list, max_length=250)

    @field_validator("available_countries", "excluded_countries")
    @classmethod
    def normalize_country_codes(cls, values: list[str]) -> list[str]:
        normalized = [normalize_country_code(value) for value in values]
        if len(normalized) != len(set(normalized)):
            raise ValueError("Country codes must be unique")
        return normalized

    @model_validator(mode="after")
    def validate_scope(self):
        if self.availability_scope == "countries" and self.availability_verified and not self.available_countries:
            raise ValueError("Verified country-scoped products require at least one available country")
        if set(self.available_countries) & set(self.excluded_countries):
            raise ValueError("A country cannot be both available and excluded")
        if self.availability_scope == "worldwide" and self.available_countries:
            raise ValueError("Worldwide products must not declare a country allow-list")
        return self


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


@router.put("/{sku}/availability", dependencies=[Depends(require_admin)])
async def update_product_availability(
    sku: str,
    payload: ProductAvailabilityUpdate,
    session: AsyncSession = Depends(get_session),
) -> dict:
    product = await session.scalar(select(Product).where(Product.sku == sku))
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    metadata = dict(product.product_metadata or {})
    metadata.update(payload.model_dump())
    product.product_metadata = metadata
    session.add(AuditEvent(
        actor_id="admin_api",
        action="product.availability.updated",
        resource_type="product",
        resource_id=product.sku,
        event_metadata={
            "availability_verified": payload.availability_verified,
            "availability_scope": payload.availability_scope,
            "available_country_count": len(payload.available_countries),
            "excluded_country_count": len(payload.excluded_countries),
        },
    ))
    await session.commit()
    return {
        "sku": product.sku,
        "availability_verified": payload.availability_verified,
        "availability_scope": payload.availability_scope,
        "available_country_count": len(payload.available_countries),
        "excluded_country_count": len(payload.excluded_countries),
    }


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
    try:
        country = normalize_country_code(destination_country)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    product = await get_customer_product_by_sku(session, sku, country)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found or not available for this destination")
    return _product_view(product)
