"""Canonical customer-facing product catalog rules shared by API and Telegram.

A product is visible only after explicit final-price and destination verification.
Without a destination country, only verified worldwide products are eligible.
"""
from __future__ import annotations

import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import Product

_COUNTRY_CODE = re.compile(r"^[A-Z]{2}$")
PRODUCT_TYPES = frozenset({
    "digital", "physical", "service", "course", "script", "guide",
    "telegram_account", "game_card", "connectivity", "mobile_topup",
    "internet_topup", "chat_service", "binance_service", "subscription",
    "software", "other",
})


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
    if metadata.get("availability_verified") is not True:
        return False
    if not metadata.get("availability_verification_reference"):
        return False
    if metadata.get("pricing_verified") is not True:
        return False
    if not metadata.get("pricing_source_offer_id") or not metadata.get("pricing_verified_cost_reference"):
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


async def list_customer_products(
    session: AsyncSession,
    destination_country: str | None = None,
    product_type: str | None = None,
) -> list[Product]:
    country = normalize_country_code(destination_country)
    statement = select(Product).where(Product.status == "published")
    statement = statement.order_by(Product.title.asc(), Product.sku.asc())
    products = (await session.scalars(statement)).all()
    return [
        product for product in products
        if is_product_available(product, country)
        and (product_type is None or customer_product_type(product) == product_type)
    ]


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
        if not metadata.get("pricing_source_offer_id") or not metadata.get("pricing_verified_cost_reference"):
            continue
        if metadata.get("availability_scope") != "countries":
            continue
        available = _country_codes(metadata.get("available_countries"))
        excluded = _country_codes(metadata.get("excluded_countries"))
        countries.update(available - excluded)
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
    return product


def customer_product_view(product: Product) -> dict:
    metadata = product.product_metadata or {}
    pricing_verified = (
        isinstance(metadata, dict)
        and metadata.get("pricing_verified") is True
        and bool(metadata.get("pricing_source_offer_id"))
        and bool(metadata.get("pricing_verified_cost_reference"))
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
