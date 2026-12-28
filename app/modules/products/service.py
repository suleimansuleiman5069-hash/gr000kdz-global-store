"""Canonical customer-facing product catalog rules shared by API and Telegram.

A product is visible only after explicit final-price and destination verification.
Without a destination country, only verified worldwide products are eligible.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.models import DigitalAsset, Product, Supplier, SupplierOffer
from app.core.profit_engine import calculate_sell_price

_COUNTRY_CODE = re.compile(r"^[A-Z]{2}$")
PRODUCT_TYPES = frozenset({
    "digital", "physical", "service", "course", "script", "guide",
    "telegram_account", "game_card", "connectivity", "mobile_topup",
    "internet_topup", "chat_service", "binance_service", "subscription",
    "software", "other",
})


def _internal_digital_asset_exists(storage_path: str | None) -> bool:
    if not storage_path or not storage_path.startswith("app/assets/digital/"):
        return False
    if ".." in Path(storage_path).parts:
        return False
    repository_root = Path(__file__).resolve().parents[3]
    candidate = (repository_root / storage_path).resolve()
    return repository_root.resolve() in candidate.parents and candidate.is_file()


def normalize_country_code(country_code: str | None) -> str | None:
    if country_code is None:
        return None
    normalized = country_code.strip().upper()
    if not _COUNTRY_CODE.fullmatch(normalized):
        raise ValueError("destination_country must be a two-letter ISO country code")
    return normalized


def _country_codes(value: object) -> set[str]:
    if not isinstance(value, list):
        return set()
    return {
        code.strip().upper()
        for code in value
        if isinstance(code, str) and _COUNTRY_CODE.fullmatch(code.strip().upper())
    }


def customer_product_type(product: Product) -> str:
    metadata = product.product_metadata or {}
    if isinstance(metadata, dict):
        display_type = metadata.get("display_type")
        if isinstance(display_type, str) and display_type in PRODUCT_TYPES:
            return display_type
    return product.product_type


def is_product_available(product: Product, destination_country: str | None = None) -> bool:
    metadata = product.product_metadata or {}
    if not isinstance(metadata, dict):
        return False
    if metadata.get("fulfillment_mode") != "internal_digital" and not settings.supplier_dispatch_enabled:
        return False
    if metadata.get("availability_verified") is not True:
        return False
    if not metadata.get("availability_verification_reference"):
        return False
    if metadata.get("pricing_verified") is not True:
        return False
    internal_digital = metadata.get("fulfillment_mode") == "internal_digital"
    if internal_digital:
        if (
            product.product_type not in {"digital", "course", "script", "guide", "software"}
            or not metadata.get("pricing_verification_reference")
            or not metadata.get("pricing_review_reference")
        ):
            return False
    elif not metadata.get("pricing_source_offer_id") or not metadata.get("pricing_verified_cost_reference"):
        return False

    scope = metadata.get("availability_scope")
    available_countries = _country_codes(metadata.get("available_countries"))
    excluded_countries = _country_codes(metadata.get("excluded_countries"))
    country = normalize_country_code(destination_country)

    if scope == "worldwide":
        if country is None:
            return not excluded_countries
        return country not in excluded_countries
    if scope == "countries":
        return (
            country is not None
            and country in available_countries
            and country not in excluded_countries
        )
    return False


def supplier_offer_covers_country(offer: SupplierOffer, country: str) -> bool:
    if offer.availability_scope == "worldwide":
        return country not in _country_codes(offer.excluded_countries)
    if offer.availability_scope == "countries":
        return (
            country in _country_codes(offer.available_countries)
            and country not in _country_codes(offer.excluded_countries)
        )
    return False


def supplier_offer_is_current(
    product: Product,
    offer: SupplierOffer,
    supplier: Supplier,
    destination_country: str | None = None,
) -> bool:
    metadata = product.product_metadata
    if not isinstance(metadata, dict):
        return False
    try:
        source_offer_id = UUID(str(metadata.get("pricing_source_offer_id")))
    except (TypeError, ValueError):
        return False
    supplier_metadata = supplier.supplier_metadata or {}
    if (
        metadata.get("pricing_verified") is not True
        or not metadata.get("pricing_review_reference")
        or source_offer_id != offer.id
        or offer.product_id != product.id
        or offer.status != "verified"
        or offer.verified_at is None
        or (offer.expires_at is not None and offer.expires_at <= datetime.now(UTC))
        or not offer.verification_reference
        or metadata.get("pricing_verified_cost_reference") != offer.verification_reference
        or offer.currency != "USD"
        or product.currency != offer.currency
        or not supplier.active
        or not supplier.settlement_terms_documented
        or not isinstance(supplier_metadata, dict)
        or not supplier_metadata.get("settlement_terms_reference")
    ):
        return False

    components = metadata.get("pricing_components_minor")
    if not isinstance(components, dict) or components != {
        "supplier_cost": offer.supplier_cost_minor,
        "shipping_cost": offer.shipping_cost_minor,
        "mandatory_fees": offer.mandatory_fees_minor,
    }:
        return False

    total_cost = (
        Decimal(offer.supplier_cost_minor + offer.shipping_cost_minor + offer.mandatory_fees_minor)
        / Decimal(100)
    )
    minimum_margin = Decimal(str(settings.minimum_profit_rate))
    minimum_price_minor = int(
        calculate_sell_price(total_cost, Decimal(0), Decimal(0), minimum_margin) * Decimal(100)
    )
    if product.base_price_minor < minimum_price_minor:
        return False

    if destination_country is None:
        if metadata.get("availability_scope") == "countries":
            return True
        return (
            metadata.get("availability_scope") == "worldwide"
            and offer.availability_scope == "worldwide"
            and not _country_codes(offer.excluded_countries)
        )
    country = normalize_country_code(destination_country)
    return (
        country is not None
        and is_product_available(product, country)
        and supplier_offer_covers_country(offer, country)
    )


async def get_current_supplier_offer(
    session: AsyncSession, product: Product
) -> tuple[SupplierOffer, Supplier] | None:
    metadata = product.product_metadata
    if not isinstance(metadata, dict):
        return None
    try:
        source_offer_id = UUID(str(metadata.get("pricing_source_offer_id")))
    except (TypeError, ValueError):
        return None
    result = await session.execute(
        select(SupplierOffer, Supplier)
        .join(Supplier, Supplier.id == SupplierOffer.supplier_id)
        .where(
            SupplierOffer.id == source_offer_id,
            SupplierOffer.product_id == product.id,
            SupplierOffer.status == "verified",
            Supplier.active.is_(True),
            Supplier.settlement_terms_documented.is_(True),
        )
    )
    matched = result.one_or_none()
    if matched is None:
        return None
    offer, supplier = matched
    if not supplier_offer_is_current(product, offer, supplier):
        return None
    return offer, supplier


async def product_publication_error(
    session: AsyncSession, product: Product
) -> str | None:
    metadata = product.product_metadata
    if not isinstance(metadata, dict):
        return "Product metadata is invalid"
    internal_digital = metadata.get("fulfillment_mode") == "internal_digital"
    if not internal_digital and not settings.supplier_dispatch_enabled:
        return "External supplier dispatch is paused"
    if (
        metadata.get("pricing_verified") is not True
        or not metadata.get("pricing_review_reference")
        or (
            internal_digital
            and not metadata.get("pricing_verification_reference")
        )
        or (
            not internal_digital
            and (
                not metadata.get("pricing_source_offer_id")
                or not metadata.get("pricing_verified_cost_reference")
            )
        )
        or product.base_price_minor <= 0
        or product.currency != "USD"
    ):
        return "A verified all-in USD final price is required"
    if (
        metadata.get("availability_verified") is not True
        or not metadata.get("availability_verification_reference")
    ):
        return "Verified destination availability and its evidence reference are required"

    scope = metadata.get("availability_scope")
    raw_available = metadata.get("available_countries", [])
    raw_excluded = metadata.get("excluded_countries", [])
    if not isinstance(raw_available, list) or not isinstance(raw_excluded, list):
        return "Destination country lists are invalid"
    available = _country_codes(raw_available)
    excluded = _country_codes(raw_excluded)
    if len(available) != len(raw_available) or len(excluded) != len(raw_excluded):
        return "Destination country lists contain invalid country codes"
    if available & excluded:
        return "A destination cannot be both available and excluded"
    if scope == "worldwide":
        if available or excluded:
            return "Worldwide availability must not contain country exceptions"
    elif scope == "countries":
        if not available:
            return "Country-scoped availability requires an explicit allow-list"
    else:
        return "A verified worldwide or country-scoped market is required"

    if metadata.get("fulfillment_mode") == "internal_digital":
        if scope != "worldwide":
            return "Internal digital assets must be explicitly worldwide"
        asset = await session.scalar(
            select(DigitalAsset).where(DigitalAsset.product_id == product.id)
        )
        if (
            asset is None
            or not asset.quality_passed
            or not asset.rights_cleared
            or not _internal_digital_asset_exists(asset.storage_path)
        ):
            return "Internal digital asset content, quality, rights and delivery path must be verified"
    else:
        source = await get_current_supplier_offer(session, product)
        if source is None:
            return "A current verified offer from an active supplier is required"
        offer, supplier = source
        destinations = {None} if scope == "worldwide" else available - excluded
        if not all(
            supplier_offer_is_current(product, offer, supplier, country)
            for country in destinations
        ):
            return "The verified supplier offer does not cover every advertised destination"

        if product.product_type in {"digital", "course", "script", "guide", "software"}:
            asset = await session.scalar(
                select(DigitalAsset).where(DigitalAsset.product_id == product.id)
            )
            if asset is None or not asset.quality_passed or not asset.rights_cleared:
                return "Digital asset quality and commercial-rights gates must pass"
    return None


async def list_customer_products(
    session: AsyncSession,
    destination_country: str | None = None,
    product_type: str | None = None,
) -> list[Product]:
    country = normalize_country_code(destination_country)
    statement = select(Product).where(Product.status == "published")
    statement = statement.order_by(Product.title.asc(), Product.sku.asc())
    products = (await session.scalars(statement)).all()
    eligible: list[Product] = []
    for product in products:
        if not is_product_available(product, country):
            continue
        if product_type is not None and customer_product_type(product) != product_type:
            continue
        if (product.product_metadata or {}).get("fulfillment_mode") == "internal_digital":
            asset = await session.scalar(
                select(DigitalAsset).where(DigitalAsset.product_id == product.id)
            )
            if (
                asset is not None
                and asset.quality_passed
                and asset.rights_cleared
                and _internal_digital_asset_exists(asset.storage_path)
            ):
                eligible.append(product)
            continue
        if not settings.supplier_dispatch_enabled:
            continue
        source = await get_current_supplier_offer(session, product)
        if source is None:
            continue
        offer, supplier = source
        if supplier_offer_is_current(product, offer, supplier, country):
            eligible.append(product)
    return eligible


async def list_customer_countries(session: AsyncSession) -> list[str]:
    statement = select(Product).where(Product.status == "published")
    products = (await session.scalars(statement)).all()
    countries: set[str] = set()
    for product in products:
        metadata = product.product_metadata or {}
        if not isinstance(metadata, dict):
            continue
        if metadata.get("availability_verified") is not True:
            continue
        if not metadata.get("availability_verification_reference"):
            continue
        if metadata.get("pricing_verified") is not True:
            continue
        if metadata.get("fulfillment_mode") == "internal_digital":
            continue
        if not settings.supplier_dispatch_enabled:
            continue
        if not metadata.get("pricing_source_offer_id") or not metadata.get("pricing_verified_cost_reference"):
            continue
        if metadata.get("availability_scope") != "countries":
            continue
        source = await get_current_supplier_offer(session, product)
        if source is None:
            continue
        offer, supplier = source
        available = _country_codes(metadata.get("available_countries"))
        excluded = _country_codes(metadata.get("excluded_countries"))
        countries.update(
            country for country in available - excluded
            if supplier_offer_is_current(product, offer, supplier, country)
        )
    return sorted(countries)


async def get_customer_product_by_id(
    session: AsyncSession,
    product_id: UUID,
    destination_country: str | None = None,
) -> Product | None:
    product = await session.scalar(
        select(Product).where(Product.id == product_id, Product.status == "published")
    )
    if product is None or not is_product_available(product, destination_country):
        return None
    if (product.product_metadata or {}).get("fulfillment_mode") == "internal_digital":
        asset = await session.scalar(
            select(DigitalAsset).where(DigitalAsset.product_id == product.id)
        )
        if (
            asset is None
            or not asset.quality_passed
            or not asset.rights_cleared
            or not _internal_digital_asset_exists(asset.storage_path)
        ):
            return None
        return product
    if not settings.supplier_dispatch_enabled:
        return None
    source = await get_current_supplier_offer(session, product)
    if source is None or not supplier_offer_is_current(product, source[0], source[1], destination_country):
        return None
    return product


async def get_customer_product_by_sku(
    session: AsyncSession,
    sku: str,
    destination_country: str | None = None,
) -> Product | None:
    product = await session.scalar(
        select(Product).where(Product.sku == sku, Product.status == "published")
    )
    if product is None or not is_product_available(product, destination_country):
        return None
    if (product.product_metadata or {}).get("fulfillment_mode") == "internal_digital":
        asset = await session.scalar(
            select(DigitalAsset).where(DigitalAsset.product_id == product.id)
        )
        if (
            asset is None
            or not asset.quality_passed
            or not asset.rights_cleared
            or not _internal_digital_asset_exists(asset.storage_path)
        ):
            return None
        return product
    source = await get_current_supplier_offer(session, product)
    if source is None or not supplier_offer_is_current(product, source[0], source[1], destination_country):
        return None
    return product


def customer_product_view(product: Product) -> dict:
    metadata = product.product_metadata or {}
    pricing_verified = (
        isinstance(metadata, dict)
        and metadata.get("pricing_verified") is True
        and (
            (
                metadata.get("fulfillment_mode") == "internal_digital"
                and bool(metadata.get("pricing_verification_reference"))
            )
            or (
                bool(metadata.get("pricing_source_offer_id"))
                and bool(metadata.get("pricing_verified_cost_reference"))
            )
        )
    )
    return {
        "id": str(product.id),
        "sku": product.sku,
        "title": product.title,
        "description": product.description,
        "product_type": customer_product_type(product),
        "status": product.status,
        "final_price_minor": product.base_price_minor if pricing_verified else None,
        "price_basis": "all_in_final_price" if pricing_verified else None,
        "currency": product.currency,
    }
