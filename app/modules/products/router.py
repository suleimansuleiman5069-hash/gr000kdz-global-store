from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_session
from app.core.models import AuditEvent, Product, Supplier, SupplierOffer
from app.core.profit_engine import calculate_sell_price, validate_profit
from app.core.security import require_admin
from app.modules.products.service import (
    customer_product_view,
    get_customer_product_by_sku,
    list_customer_products,
    normalize_country_code,
    PRODUCT_TYPES,
    product_publication_error,
)

router = APIRouter(prefix="/products", tags=["products"])
MAX_MINOR_UNITS = 9_223_372_036_854_775_807


class ProductCreate(BaseModel):
    sku: str = Field(min_length=3, max_length=64)
    title: str = Field(min_length=3, max_length=255)
    description: str | None = None
    product_type: str = Field(min_length=3, max_length=32)
    base_price_minor: int = Field(ge=0, le=MAX_MINOR_UNITS)
    currency: Literal["USD"] = "USD"

    @field_validator("product_type")
    @classmethod
    def validate_product_type(cls, value: str) -> str:
        if value not in PRODUCT_TYPES:
            raise ValueError("Unsupported product type")
        return value


class ProductPriceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_offer_id: UUID
    pricing_review_reference: str = Field(min_length=3, max_length=120)


class ProductPublishRequest(BaseModel):
    publish_confirmed: Literal[True]


class ProductAvailabilityUpdate(BaseModel):
    availability_verified: bool
    availability_verification_reference: str | None = Field(default=None, min_length=3, max_length=120)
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
        if self.availability_verified and not self.availability_verification_reference:
            raise ValueError("Verified availability requires a verification reference")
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

    result = await session.execute(
        select(SupplierOffer, Supplier)
        .join(Supplier, Supplier.id == SupplierOffer.supplier_id)
        .where(
            SupplierOffer.id == payload.supplier_offer_id,
            SupplierOffer.product_id == product.id,
            SupplierOffer.status == "verified",
            Supplier.active.is_(True),
            Supplier.settlement_terms_documented.is_(True),
        )
    )
    matched = result.one_or_none()
    if matched is None:
        raise HTTPException(
            status_code=409,
            detail="Pricing requires a verified offer from an active supplier",
        )
    offer, supplier = matched
    supplier_metadata = supplier.supplier_metadata or {}
    if (
        not isinstance(supplier_metadata, dict)
        or not supplier_metadata.get("settlement_terms_reference")
    ):
        raise HTTPException(status_code=409, detail="Supplier settlement terms reference is missing")
    if (
        offer.verified_at is None
        or not offer.verification_reference
        or (offer.expires_at is not None and offer.expires_at <= datetime.now(UTC))
    ):
        raise HTTPException(status_code=409, detail="Supplier offer verification is missing or expired")
    if offer.currency != "USD" or offer.currency != product.currency:
        raise HTTPException(
            status_code=409,
            detail="Supplier offer currency must match the product's verified USD pricing currency",
        )

    minor_unit = Decimal("100")
    supplier_cost = Decimal(offer.supplier_cost_minor) / minor_unit
    shipping_cost = Decimal(offer.shipping_cost_minor) / minor_unit
    fees = Decimal(offer.mandatory_fees_minor) / minor_unit
    minimum_profit_rate = Decimal(str(settings.minimum_profit_rate))
    sell_price = calculate_sell_price(
        supplier_cost, shipping_cost, fees, minimum_profit_rate
    )
    if not validate_profit(
        sell_price, supplier_cost, shipping_cost, fees, minimum_profit_rate
    ):
        raise HTTPException(status_code=422, detail="Calculated final price does not meet the server margin floor")

    final_price_minor = int(sell_price * minor_unit)
    if final_price_minor > MAX_MINOR_UNITS:
        raise HTTPException(status_code=422, detail="Final price exceeds the supported currency amount range")
    metadata = product.product_metadata if isinstance(product.product_metadata, dict) else {}
    metadata.update({
        "pricing_verified": True,
        "pricing_model": "minimum_gross_margin_on_sell_price",
        "pricing_source_offer_id": str(offer.id),
        "pricing_verified_cost_reference": offer.verification_reference,
        "pricing_review_reference": payload.pricing_review_reference,
        "pricing_components_minor": {
            "supplier_cost": offer.supplier_cost_minor,
            "shipping_cost": offer.shipping_cost_minor,
            "mandatory_fees": offer.mandatory_fees_minor,
        },
        "minimum_profit_rate": str(minimum_profit_rate),
        "final_price_minor": final_price_minor,
    })
    product.product_metadata = metadata
    product.base_price_minor = final_price_minor
    product.currency = offer.currency
    session.add(AuditEvent(
        actor_id="admin_api",
        action="product.final_price.verified",
        resource_type="product",
        resource_id=product.sku,
        event_metadata={
            "currency": product.currency,
            "final_price_minor": final_price_minor,
            "supplier_offer_id": str(offer.id),
            "supplier_code": supplier.supplier_code,
            "supplier_offer_code": offer.supplier_offer_code,
            "supplier_cost_minor": offer.supplier_cost_minor,
            "shipping_cost_minor": offer.shipping_cost_minor,
            "mandatory_fees_minor": offer.mandatory_fees_minor,
            "minimum_profit_rate": str(minimum_profit_rate),
            "verification_reference": offer.verification_reference,
            "pricing_review_reference": payload.pricing_review_reference,
        },
    ))
    await session.commit()
    return {
        "sku": product.sku,
        "final_price_minor": final_price_minor,
        "currency": product.currency,
        "minimum_profit_rate": str(minimum_profit_rate),
        "profit_measure": "gross_margin_on_sell_price",
        "supplier_offer_id": str(offer.id),
        "pricing_verified": True,
    }


@router.post("/{sku}/publish", dependencies=[Depends(require_admin)])
async def publish_product(
    sku: str,
    payload: ProductPublishRequest,
    session: AsyncSession = Depends(get_session),
) -> dict:
    product = await session.scalar(
        select(Product).where(Product.sku == sku).with_for_update()
    )
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    if product.status not in {"draft", "review"}:
        raise HTTPException(status_code=409, detail="Only draft or review products can be published")
    publication_error = await product_publication_error(session, product)
    if publication_error:
        raise HTTPException(status_code=422, detail=publication_error)

    metadata = product.product_metadata if isinstance(product.product_metadata, dict) else {}
    product.status = "published"
    session.add(AuditEvent(
        actor_id="admin_api",
        action="product.published",
        resource_type="product",
        resource_id=product.sku,
        event_metadata={
            "product_type": product.product_type,
            "pricing_source_offer_id": metadata.get("pricing_source_offer_id"),
            "availability_scope": metadata.get("availability_scope"),
            "availability_verification_reference": metadata.get("availability_verification_reference"),
        },
    ))
    await session.commit()
    await session.refresh(product)
    return {"published": _product_view(product)}



