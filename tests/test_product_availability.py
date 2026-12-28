from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.config import settings
from app.modules.products.router import ProductAvailabilityUpdate, ProductCreate, ProductPriceUpdate
from app.modules.products.service import (
    PRODUCT_TYPES,
    customer_product_type,
    customer_product_view,
    is_product_available,
    list_customer_countries,
    normalize_country_code,
)


def product(metadata):
    return SimpleNamespace(
        id=uuid4(), product_metadata=metadata, base_price_minor=11177, currency="USD"
    )


def test_unverified_or_unknown_availability_is_never_customer_visible() -> None:
    assert not is_product_available(product({}), "DZ")
    assert not is_product_available(product({"availability_scope": "worldwide"}), "DZ")
    assert not is_product_available(
        product({"availability_verified": True,
        "availability_verification_reference": "market-check-2026-001", "availability_scope": "unknown", "pricing_verified": True}), "DZ"
    )


def test_verified_worldwide_product_is_visible_without_country(monkeypatch) -> None:
    monkeypatch.setattr(settings, "supplier_dispatch_enabled", True)
    item = product({
        "availability_verified": True,
        "availability_verification_reference": "market-check-2026-001",
        "pricing_verified": True,
        "pricing_source_offer_id": "offer-verified-001",
        "pricing_verified_cost_reference": "supplier-check-001",
        "availability_scope": "worldwide",
        "available_countries": [],
        "excluded_countries": [],
    })
    assert is_product_available(item)
    assert is_product_available(item, "dz")


def test_worldwide_exclusions_require_a_known_destination(monkeypatch) -> None:
    monkeypatch.setattr(settings, "supplier_dispatch_enabled", True)
    item = product({
        "availability_verified": True,
        "availability_verification_reference": "market-check-2026-001",
        "pricing_verified": True,
        "pricing_source_offer_id": "offer-verified-001",
        "pricing_verified_cost_reference": "supplier-check-001",
        "availability_scope": "worldwide",
        "excluded_countries": ["US"],
    })
    assert not is_product_available(item)
    assert not is_product_available(item, "us")
    assert is_product_available(item, "DZ")


def test_country_limited_product_requires_matching_country(monkeypatch) -> None:
    monkeypatch.setattr(settings, "supplier_dispatch_enabled", True)
    item = product({
        "availability_verified": True,
        "availability_verification_reference": "market-check-2026-001",
        "pricing_verified": True,
        "pricing_source_offer_id": "offer-verified-001",
        "pricing_verified_cost_reference": "supplier-check-001",
        "availability_scope": "countries",
        "available_countries": ["DZ", "FR"],
    })
    assert not is_product_available(item)
    assert is_product_available(item, "dz")
    assert is_product_available(item, "FR")
    assert not is_product_available(item, "US")


def test_country_codes_are_normalized_and_validated() -> None:
    assert normalize_country_code(" dz ") == "DZ"
    assert normalize_country_code(None) is None
    with pytest.raises(ValueError):
        normalize_country_code("DZA")


def test_verified_country_scope_requires_a_nonempty_allow_list() -> None:
    with pytest.raises(ValidationError):
        ProductAvailabilityUpdate(
            availability_verified=True,
            availability_verification_reference="market-check-2026-001",
            availability_scope="countries",
            available_countries=[],
        )


def test_availability_update_normalizes_country_codes() -> None:
    payload = ProductAvailabilityUpdate(
        availability_verified=True,
        availability_verification_reference="market-check-2026-001",
        availability_scope="countries",
        available_countries=["dz", "fr"],
    )
    assert payload.available_countries == ["DZ", "FR"]


def test_availability_update_rejects_conflicting_country_lists() -> None:
    with pytest.raises(ValidationError):
        ProductAvailabilityUpdate(
            availability_verified=True,
            availability_verification_reference="market-check-2026-001",
            availability_scope="countries",
            available_countries=["DZ"],
            excluded_countries=["dz"],
        )


def test_worldwide_scope_does_not_accept_an_allow_list() -> None:
    with pytest.raises(ValidationError):
        ProductAvailabilityUpdate(
            availability_verified=True,
            availability_verification_reference="market-check-2026-001",
            availability_scope="worldwide",
            available_countries=["DZ"],
        )



def test_catalog_requires_both_market_and_final_price_verification() -> None:
    item = product({
        "availability_verified": True,
        "availability_verification_reference": "market-check-2026-001",
        "availability_scope": "worldwide",
    })
    assert not is_product_available(item)


def test_price_update_uses_a_verified_supplier_offer_reference() -> None:
    payload = ProductPriceUpdate(
        supplier_offer_id=uuid4(),
        pricing_review_reference="price-review-2026-001",
    )
    assert payload.pricing_review_reference == "price-review-2026-001"
    with pytest.raises(ValidationError):
        ProductPriceUpdate(
            supplier_offer_id=uuid4(),
            pricing_review_reference="price-review-2026-001",
            supplier_cost_minor=1000,
        )
    with pytest.raises(ValidationError):
        ProductPriceUpdate(
            supplier_offer_id=uuid4(),
            pricing_review_reference="price-review-2026-001",
            minimum_profit_rate="0.01",
        )


class _ScalarResult:
    def __init__(self, values):
        self.values = values

    def all(self):
        return self.values


class _OneResult:
    def __init__(self, value):
        self.value = value

    def one_or_none(self):
        return self.value


class _FakeSession:
    def __init__(self, products, offer=None, supplier=None):
        self.products = products
        self.offer = offer
        self.supplier = supplier

    async def scalars(self, statement):
        return _ScalarResult(self.products)

    async def execute(self, statement):
        if self.offer is None or self.supplier is None:
            return _OneResult(None)
        return _OneResult((self.offer, self.supplier))


@pytest.mark.asyncio
async def test_destination_picker_lists_only_live_verified_supplier_markets(monkeypatch) -> None:
    monkeypatch.setattr(settings, "supplier_dispatch_enabled", True)
    offer_id = uuid4()
    first = product({
        "availability_verified": True,
        "availability_verification_reference": "market-check-2026-001",
        "pricing_verified": True,
        "pricing_source_offer_id": str(offer_id),
        "pricing_verified_cost_reference": "supplier-check-001",
        "pricing_review_reference": "price-review-001",
        "pricing_components_minor": {
            "supplier_cost": 9500,
            "shipping_cost": 0,
            "mandatory_fees": 0,
        },
        "availability_scope": "countries",
        "available_countries": ["DZ", "FR"],
        "excluded_countries": ["FR"],
    })
    products = [
        first,
        product({
            "availability_verified": True,
            "availability_verification_reference": "market-check-2026-001",
            "pricing_verified": False,
            "availability_scope": "countries",
            "available_countries": ["US"],
        }),
    ]
    offer = SimpleNamespace(
        id=offer_id,
        product_id=first.id,
        status="verified",
        verified_at=datetime.now(UTC),
        expires_at=None,
        verification_reference="supplier-check-001",
        currency="USD",
        supplier_cost_minor=9500,
        shipping_cost_minor=0,
        mandatory_fees_minor=0,
        availability_scope="countries",
        available_countries=["DZ", "FR"],
        excluded_countries=[],
    )
    supplier = SimpleNamespace(
        active=True,
        settlement_terms_documented=True,
        supplier_metadata={"settlement_terms_reference": "contract-ref-001"},
    )
    session = _FakeSession(products, offer, supplier)
    assert await list_customer_countries(session) == ["DZ"]


def test_canonical_product_taxonomy_covers_global_store_verticals() -> None:
    expected = {
        "digital", "physical", "service", "course", "script", "guide",
        "telegram_account", "game_card", "connectivity", "mobile_topup",
        "internet_topup", "chat_service", "binance_service", "subscription",
        "software", "other",
    }
    assert PRODUCT_TYPES == expected
    for product_type in expected:
        assert ProductCreate(
            sku=f"SKU-{product_type}",
            title="Catalog item",
            product_type=product_type,
            base_price_minor=0,
        ).product_type == product_type
    with pytest.raises(ValidationError):
        ProductCreate(
            sku="SKU-INVALID", title="Invalid", product_type="unlisted", base_price_minor=0
        )
    with pytest.raises(ValidationError):
        ProductCreate(
            sku="SKU-EUR", title="Non-USD", product_type="digital",
            base_price_minor=100, currency="EUR",
        )


def test_legacy_digital_guide_uses_guide_category() -> None:
    legacy = SimpleNamespace(
        product_type="digital", product_metadata={"display_type": "guide"}
    )
    assert customer_product_type(legacy) == "guide"


def test_worldwide_scope_rejects_exclusions_without_an_explicit_allow_list() -> None:
    with pytest.raises(ValidationError):
        ProductAvailabilityUpdate(
            availability_verified=True,
            availability_verification_reference="market-check-2026-001",
            availability_scope="worldwide",
            excluded_countries=["US"],
        )


def test_public_product_view_exposes_only_the_final_price_contract() -> None:
    item = SimpleNamespace(
        id="product-id", sku="SKU-001", title="Catalog item", description="Public",
        product_type="digital", status="published", base_price_minor=11177,
        currency="USD", product_metadata={
            "pricing_verified": True,
            "pricing_source_offer_id": "offer-verified-001",
            "pricing_verified_cost_reference": "supplier-check-001",
            "pricing_components_minor": {"supplier_cost": 9500},
        },
    )
    view = customer_product_view(item)
    assert view["final_price_minor"] == 11177
    assert view["price_basis"] == "all_in_final_price"
    assert "pricing_components_minor" not in view
    assert "base_price_minor" not in view


def test_price_update_rejects_client_supplied_cost_components() -> None:
    with pytest.raises(ValidationError):
        ProductPriceUpdate(
            supplier_offer_id=uuid4(),
            pricing_review_reference="price-review-001",
            supplier_cost_minor=1000,
            shipping_cost_minor=0,
            fees_minor=0,
        )



@pytest.mark.asyncio
async def test_product_publication_fails_closed_without_current_supplier_offer(monkeypatch) -> None:
    monkeypatch.setattr(settings, "supplier_dispatch_enabled", True)
    from app.modules.products.service import product_publication_error

    candidate = SimpleNamespace(
        id=uuid4(),
        product_type="physical",
        status="draft",
        currency="USD",
        base_price_minor=11177,
        product_metadata={
            "pricing_verified": True,
            "pricing_source_offer_id": "not-a-uuid",
            "pricing_verified_cost_reference": "supplier-check-001",
            "pricing_review_reference": "price-review-001",
            "pricing_components_minor": {
                "supplier_cost": 9500, "shipping_cost": 0, "mandatory_fees": 0
            },
            "availability_verified": True,
            "availability_verification_reference": "market-check-2026-001",
            "availability_scope": "worldwide",
            "available_countries": [],
            "excluded_countries": [],
        },
    )
    error = await product_publication_error(_FakeSession([]), candidate)
    assert error == "A current verified offer from an active supplier is required"
