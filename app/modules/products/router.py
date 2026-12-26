from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_session
from app.core.models import AuditEvent, Product
from app.core.profit_engine import calculate_sell_price, validate_profit
from app.core.security import require_admin
from app.modules.products.service import (
    customer_product_view,
    get_customer_product_by_sku,
    list_customer_products,
    normalize_country_code,
    PRODUCT_TYPES,
)

router = APIRouter(prefix="/products", tags=["products"])
MAX_MINOR_UNITS = 9_223_372_036_854_775_807


class ProductCreate(BaseModel):
    sku: str = Field(min_length=3, max_length=64)
    title: str = Field(min_length=3, max_length=255)
    description: str | None = None
    product_type: str = Field(min_length=3, max_length=32)
    base_price_minor: int = Field(ge=0, le=MAX_MINOR_UNITS)
    currency: str = Field(default="USD", pattern="^[A-Za-z]{3}$")

    @field_validator("product_type")
    @classmethod
    def validate_product_type(cls, value: str) -> str:
        if value not in PRODUCT_TYPES:
            raise ValueError("Unsupported product type")
        return value


class ProductPriceUpdate(BaseModel):
    supplier_cost_minor: int = Field(ge=0, le=MAX_MINOR_UNITS)
    shipping_cost_minor: int = Field(ge=0, le=MAX_MINOR_UNITS)
    fees_minor: int = Field(ge=0, le=MAX_MINOR_UNITS, description="Combined payment, FX, tax, and other mandatory fees")
    minimum_profit_rate: Decimal = Field(
        default=Decimal(str(settings.minimum_profit_rate)),
        ge=Decimal(str(settings.minimum_profit_rate)),
        lt=1,
    )
    currency: str = Field(default="USD", pattern="^[A-Za-z]{3}$")
    costs_reviewed: Literal[True]
    cost_review_reference: str = Field(min_length=3, max_length=120)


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
        if self.availability_scope == "worldwide" and self.excluded_countries:
            raise ValueError("Use an explicit country allow-list when a worldwide offer has exclusions")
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


@router.put("/{sku}/price", dependencies=[Depends(require_admin)])
async def update_product_price(
    sku: str,
    payload: ProductPriceUpdate,
    session: AsyncSession = Depends(get_session),
) -> dict:
    product = await session.scalar(select(Product).where(Product.sku == sku))
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")

    minor_unit = Decimal("100")
    supplier_cost = Decimal(payload.supplier_cost_minor) / minor_unit
    shipping_cost = Decimal(payload.shipping_cost_minor) / minor_unit
    fees = Decimal(payload.fees_minor) / minor_unit
    sell_price = calculate_sell_price(
        supplier_cost, shipping_cost, fees, payload.minimum_profit_rate
    )
    if not validate_profit(
        sell_price, supplier_cost, shipping_cost, fees, payload.minimum_profit_rate
    ):
        raise HTTPException(status_code=422, detail="Calculated final price does not meet the margin floor")

    final_price_minor = int(sell_price * minor_unit)
    if final_price_minor > MAX_MINOR_UNITS:
        raise HTTPException(status_code=422, detail="Final price exceeds the supported currency amount range")
    metadata = dict(product.product_metadata or {})
    metadata.update({
        "pricing_verified": True,
        "pricing_model": "minimum_gross_margin_on_sell_price",
        "pricing_verified_cost_reference": payload.cost_review_reference,
        "pricing_components_minor": {
            "supplier_cost": payload.supplier_cost_minor,
            "shipping_cost": payload.shipping_cost_minor,
            "mandatory_fees": payload.fees_minor,
        },
        "minimum_profit_rate": str(payload.minimum_profit_rate),
        "final_price_minor": final_price_minor,
    })
    product.product_metadata = metadata
    product.base_price_minor = final_price_minor
    product.currency = payload.currency.upper()
    session.add(AuditEvent(
        actor_id="admin_api",
        action="product.final_price.verified",
        resource_type="product",
        resource_id=product.sku,
        event_metadata={
            "currency": product.currency,
            "final_price_minor": final_price_minor,
            "supplier_cost_minor": payload.supplier_cost_minor,
            "shipping_cost_minor": payload.shipping_cost_minor,
            "mandatory_fees_minor": payload.fees_minor,
            "minimum_profit_rate": str(payload.minimum_profit_rate),
            "cost_review_reference": payload.cost_review_reference,
        },
    ))
    await session.commit()
    return {
        "sku": product.sku,
        "final_price_minor": final_price_minor,
        "currency": product.currency,
        "minimum_profit_rate": str(payload.minimum_profit_rate),
        "profit_measure": "gross_margin_on_sell_price",
        "pricing_verified": True,
    }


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
        "pricing_policy": "verified_final_all_in_price",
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
