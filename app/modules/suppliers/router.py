from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_session
from app.core.models import AuditEvent, Product, Supplier, SupplierOffer
from app.core.profit_engine import calculate_sell_price
from app.core.security import require_admin
from app.core.supplier_matching import SupplierOffer as ScoredOffer
from app.core.supplier_matching import (
    composite_supplier_score,
    match_suppliers,
    relative_cost_score,
)
from app.modules.products.service import normalize_country_code

router = APIRouter(prefix="/suppliers", tags=["suppliers"], dependencies=[Depends(require_admin)])


class SupplierCreate(BaseModel):
    supplier_code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=255)
    settlement_terms_documented: Literal[True]
    settlement_terms_reference: str = Field(min_length=3, max_length=120)


class SupplierActivation(BaseModel):
    activation_confirmed: Literal[True]


class SupplierDeactivation(BaseModel):
    deactivation_confirmed: Literal[True]
    reason: str = Field(min_length=3, max_length=200)


class SupplierOfferCreate(BaseModel):
    supplier_code: str = Field(min_length=2, max_length=64)
    product_sku: str = Field(min_length=3, max_length=64)
    supplier_offer_code: str = Field(min_length=2, max_length=128)
    supplier_reference: str | None = Field(default=None, max_length=128)
    supplier_cost_minor: int = Field(gt=0, le=9_223_372_036_854_775_807)
    shipping_cost_minor: int = Field(default=0, ge=0, le=9_223_372_036_854_775_807)
    mandatory_fees_minor: int = Field(default=0, ge=0, le=9_223_372_036_854_775_807)
    currency: Literal["USD"] = "USD"
    availability_scope: Literal["worldwide", "countries"]
    available_countries: list[str] = Field(default_factory=list, max_length=250)
    excluded_countries: list[str] = Field(default_factory=list, max_length=250)
    lead_time_seconds: int | None = Field(default=None, ge=0, le=2_147_483_647)
    expires_at: datetime | None = None

    @field_validator("available_countries", "excluded_countries")
    @classmethod
    def normalize_countries(cls, values: list[str]) -> list[str]:
        normalized = [normalize_country_code(value) for value in values]
        if len(normalized) != len(set(normalized)):
            raise ValueError("Country codes must be unique")
        return normalized

    @field_validator("expires_at")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("expires_at must include a timezone")
        return value

    @model_validator(mode="after")
    def validate_market_scope(self):
        if set(self.available_countries) & set(self.excluded_countries):
            raise ValueError("A country cannot be both available and excluded")
        if self.availability_scope == "countries" and not self.available_countries:
            raise ValueError("Country-scoped offers require an explicit country allow-list")
        if self.availability_scope == "worldwide" and self.available_countries:
            raise ValueError("Worldwide offers must not declare a country allow-list")
        if self.availability_scope == "worldwide" and self.excluded_countries:
            raise ValueError("Offers with exclusions must use an explicit country allow-list")
        if self.expires_at is not None and self.expires_at <= datetime.now(UTC):
            raise ValueError("Supplier offer expiry must be in the future")
        return self


class SupplierOfferVerification(BaseModel):
    verified: Literal[True]
    verification_reference: str = Field(min_length=3, max_length=128)


class SupplierOfferDisable(BaseModel):
    disable_confirmed: Literal[True]
    reason: str = Field(min_length=3, max_length=200)


def _supplier_terms_valid(supplier: Supplier) -> bool:
    metadata = supplier.supplier_metadata or {}
    return bool(
        supplier.active
        and supplier.settlement_terms_documented
        and isinstance(metadata, dict)
        and metadata.get("settlement_terms_reference")
    )


def _offer_available(offer: SupplierOffer, country: str) -> bool:
    if offer.availability_scope == "worldwide":
        return country not in set(offer.excluded_countries or [])
    if offer.availability_scope == "countries":
        return (
            country in set(offer.available_countries or [])
            and country not in set(offer.excluded_countries or [])
        )
    return False


@router.post("", status_code=201)
async def create_supplier(payload: SupplierCreate, session: AsyncSession = Depends(get_session)) -> dict:
    existing = await session.scalar(select(Supplier).where(Supplier.supplier_code == payload.supplier_code))
    if existing:
        raise HTTPException(status_code=409, detail="Supplier code already exists")
    supplier = Supplier(
        supplier_code=payload.supplier_code,
        name=payload.name,
        settlement_model="post_sale",
        settlement_terms_documented=True,
        supplier_metadata={"settlement_terms_reference": payload.settlement_terms_reference},
        active=False,
    )
    session.add(supplier)
    session.add(AuditEvent(
        actor_id="admin_api",
        action="supplier.created_inactive",
        resource_type="supplier",
        resource_id=payload.supplier_code,
        event_metadata={"settlement_terms_reference": payload.settlement_terms_reference},
    ))
    await session.commit()
    await session.refresh(supplier)
    return {
        "id": str(supplier.id),
        "supplier_code": supplier.supplier_code,
        "active": supplier.active,
        "settlement_terms_documented": supplier.settlement_terms_documented,
    }


@router.put("/{supplier_code}/activate")
async def activate_supplier(
    supplier_code: str,
    payload: SupplierActivation,
    session: AsyncSession = Depends(get_session),
) -> dict:
    supplier = await session.scalar(select(Supplier).where(Supplier.supplier_code == supplier_code))
    if supplier is None:
        raise HTTPException(status_code=404, detail="Supplier not found")
    reference = (supplier.supplier_metadata or {}).get("settlement_terms_reference")
    if not supplier.settlement_terms_documented or not reference:
        raise HTTPException(status_code=422, detail="Documented settlement terms are required")
    supplier.active = True
    session.add(AuditEvent(
        actor_id="admin_api",
        action="supplier.activated",
        resource_type="supplier",
        resource_id=supplier.supplier_code,
        event_metadata={"settlement_terms_reference": reference},
    ))
    await session.commit()
    return {"supplier_code": supplier.supplier_code, "active": True}


@router.put("/{supplier_code}/deactivate")
async def deactivate_supplier(
    supplier_code: str,
    payload: SupplierDeactivation,
    session: AsyncSession = Depends(get_session),
) -> dict:
    supplier = await session.scalar(
        select(Supplier).where(Supplier.supplier_code == supplier_code).with_for_update()
    )
    if supplier is None:
        raise HTTPException(status_code=404, detail="Supplier not found")
    supplier.active = False
    disabled_result = await session.execute(
        update(SupplierOffer)
        .where(SupplierOffer.supplier_id == supplier.id, SupplierOffer.status == "verified")
        .values(status="disabled")
    )
    session.add(AuditEvent(
        actor_id="admin_api",
        action="supplier.deactivated",
        resource_type="supplier",
        resource_id=supplier.supplier_code,
        event_metadata={
            "reason": payload.reason,
            "verified_offers_disabled": disabled_result.rowcount or 0,
        },
    ))
    await session.commit()
    return {
        "supplier_code": supplier.supplier_code,
        "active": False,
        "verified_offers_disabled": disabled_result.rowcount or 0,
    }


@router.get("")
async def list_suppliers(session: AsyncSession = Depends(get_session)) -> dict:
    result = await session.scalars(select(Supplier).order_by(Supplier.name.asc()))
    return {"suppliers": [
        {"id": str(s.id), "supplier_code": s.supplier_code, "name": s.name,
         "active": s.active, "settlement_terms_documented": s.settlement_terms_documented}
        for s in result.all()
    ]}


@router.post("/offers", status_code=201)
async def create_supplier_offer(
    payload: SupplierOfferCreate,
    session: AsyncSession = Depends(get_session),
) -> dict:
    supplier = await session.scalar(select(Supplier).where(Supplier.supplier_code == payload.supplier_code))
    if supplier is None:
        raise HTTPException(status_code=404, detail="Supplier not found")
    if not _supplier_terms_valid(supplier):
        raise HTTPException(status_code=409, detail="Supplier must be explicitly activated with documented settlement terms")
    product = await session.scalar(select(Product).where(Product.sku == payload.product_sku))
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    existing = await session.scalar(select(SupplierOffer).where(
        SupplierOffer.supplier_id == supplier.id,
        SupplierOffer.supplier_offer_code == payload.supplier_offer_code,
    ))
    if existing:
        raise HTTPException(status_code=409, detail="Supplier offer code already exists")
    offer = SupplierOffer(
        supplier_id=supplier.id,
        product_id=product.id,
        supplier_offer_code=payload.supplier_offer_code,
        supplier_reference=payload.supplier_reference,
        supplier_cost_minor=payload.supplier_cost_minor,
        shipping_cost_minor=payload.shipping_cost_minor,
        mandatory_fees_minor=payload.mandatory_fees_minor,
        currency=payload.currency,
        availability_scope=payload.availability_scope,
        available_countries=payload.available_countries,
        excluded_countries=payload.excluded_countries,
        lead_time_seconds=payload.lead_time_seconds,
        expires_at=payload.expires_at,
        status="draft",
    )
    session.add(offer)
    session.add(AuditEvent(
        actor_id="admin_api",
        action="supplier.offer.created_draft",
        resource_type="supplier_offer",
        resource_id=payload.supplier_offer_code,
        event_metadata={
            "supplier_code": supplier.supplier_code,
            "product_sku": product.sku,
            "currency": payload.currency,
            "availability_scope": payload.availability_scope,
        },
    ))
    await session.commit()
    await session.refresh(offer)
    return {
        "id": str(offer.id),
        "supplier_offer_code": offer.supplier_offer_code,
        "product_sku": product.sku,
        "status": offer.status,
        "verified": False,
    }


@router.put("/offers/{offer_id}/verify")
async def verify_supplier_offer(
    offer_id: UUID,
    payload: SupplierOfferVerification,
    session: AsyncSession = Depends(get_session),
) -> dict:
    offer = await session.scalar(select(SupplierOffer).where(SupplierOffer.id == offer_id))
    if offer is None:
        raise HTTPException(status_code=404, detail="Supplier offer not found")
    supplier = await session.scalar(select(Supplier).where(Supplier.id == offer.supplier_id))
    if supplier is None or not _supplier_terms_valid(supplier):
        raise HTTPException(status_code=409, detail="Supplier is not active under documented terms")
    if offer.status == "disabled":
        raise HTTPException(status_code=409, detail="Disabled supplier offers cannot be re-verified")
    if offer.expires_at is not None and offer.expires_at <= datetime.now(UTC):
        raise HTTPException(status_code=422, detail="Expired supplier offers cannot be verified")
    offer.status = "verified"
    offer.verification_reference = payload.verification_reference
    offer.verified_at = datetime.now(UTC)
    session.add(AuditEvent(
        actor_id="admin_api",
        action="supplier.offer.verified",
        resource_type="supplier_offer",
        resource_id=str(offer.id),
        event_metadata={
            "supplier_code": supplier.supplier_code,
            "verification_reference": payload.verification_reference,
        },
    ))
    await session.commit()
    return {"id": str(offer.id), "status": offer.status, "verified": True}


@router.put("/offers/{offer_id}/disable")
async def disable_supplier_offer(
    offer_id: UUID,
    payload: SupplierOfferDisable,
    session: AsyncSession = Depends(get_session),
) -> dict:
    offer = await session.scalar(
        select(SupplierOffer).where(SupplierOffer.id == offer_id).with_for_update()
    )
    if offer is None:
        raise HTTPException(status_code=404, detail="Supplier offer not found")
    offer.status = "disabled"
    session.add(AuditEvent(
        actor_id="admin_api",
        action="supplier.offer.disabled",
        resource_type="supplier_offer",
        resource_id=str(offer.id),
        event_metadata={"reason": payload.reason},
    ))
    await session.commit()
    return {"id": str(offer.id), "status": offer.status}


@router.get("/products/{product_sku}/offers")
async def ranked_product_offers(
    product_sku: str,
    destination_country: str = Query(min_length=2, max_length=2, pattern="^[A-Za-z]{2}$"),
    session: AsyncSession = Depends(get_session),
) -> dict:
    country = normalize_country_code(destination_country)
    product = await session.scalar(select(Product).where(Product.sku == product_sku))
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    result = await session.execute(
        select(SupplierOffer, Supplier)
        .join(Supplier, Supplier.id == SupplierOffer.supplier_id)
        .where(
            SupplierOffer.product_id == product.id,
            SupplierOffer.status == "verified",
            Supplier.active.is_(True),
            Supplier.settlement_terms_documented.is_(True),
            SupplierOffer.currency == product.currency,
        )
    )
    now = datetime.now(UTC)
    rows = [
        (offer, supplier)
        for offer, supplier in result.all()
        if (offer.expires_at is None or offer.expires_at > now)
        and _supplier_terms_valid(supplier)
        and offer.verified_at is not None
        and offer.verification_reference
        and _offer_available(offer, country)
    ]
    landed_costs = {
        str(offer.id): offer.supplier_cost_minor + offer.shipping_cost_minor + offer.mandatory_fees_minor
        for offer, _supplier in rows
    }
    lowest_cost = min(landed_costs.values()) if landed_costs else 0
    highest_cost = max(landed_costs.values()) if landed_costs else 0
    scored = [
        ScoredOffer(
            supplier_id=str(offer.id),
            country_code=country,
            base_cost_minor=offer.supplier_cost_minor + offer.mandatory_fees_minor,
            shipping_cost_minor=offer.shipping_cost_minor,
            active=True,
            reliability_score=float(supplier.reliability_score),
            cost_score=relative_cost_score(landed_costs[str(offer.id)], lowest_cost, highest_cost),
            speed_score=float(supplier.speed_score),
            quality_score=float(supplier.quality_score),
            coverage_score=float(supplier.coverage_score),
        )
        for offer, supplier in rows
    ]
    ranked = match_suppliers(scored, country, Decimal(str(settings.minimum_profit_rate)))
    by_supplier = {str(offer.id): (offer, supplier) for offer, supplier in rows}
    ranked.sort(
        key=lambda item: (
            composite_supplier_score(item),
            -(
                by_supplier[item.supplier_id][0].supplier_cost_minor
                + by_supplier[item.supplier_id][0].shipping_cost_minor
                + by_supplier[item.supplier_id][0].mandatory_fees_minor
            ),
        ),
        reverse=True,
    )
    offers = []
    for item in ranked:
        offer, supplier = by_supplier[item.supplier_id]
        total_cost = (
            Decimal(offer.supplier_cost_minor + offer.shipping_cost_minor + offer.mandatory_fees_minor)
            / Decimal(100)
        )
        sell_price = calculate_sell_price(
            total_cost, Decimal(0), Decimal(0), Decimal(str(settings.minimum_profit_rate))
        )
        offers.append({
            "supplier_code": supplier.supplier_code,
            "supplier_offer_code": offer.supplier_offer_code,
            "total_landed_cost_minor": int(total_cost * 100),
            "recommended_final_price_minor": int(sell_price * 100),
            "currency": offer.currency,
            "lead_time_seconds": offer.lead_time_seconds,
            "supplier_score": round(composite_supplier_score(item), 2),
            "verification_reference": offer.verification_reference,
        })
    return {
        "product_sku": product.sku,
        "destination_country": country,
        "ranking_policy": "reliability_30_cost_25_speed_20_quality_15_coverage_10",
        "offers": offers,
        "count": len(offers),
        "selection_automatic": False,
        "supplier_submission_enabled": False,
    }
