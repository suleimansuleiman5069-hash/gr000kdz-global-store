from types import SimpleNamespace

from app.core.config import settings
from app.modules.products.service import (
    customer_product_view,
    is_product_available,
    normalize_country_code,
)


def _internal_product():
    return SimpleNamespace(
        id="ed7d3f75-6627-47c4-92cd-a386a9df5f8a",
        sku="DIGITAL-LAUNCH-CHECKLIST-101",
        title="Global Digital Product Launch Checklist",
        description="A practical digital launch guide.",
        product_type="digital",
        status="published",
        base_price_minor=900,
        currency="USD",
        product_metadata={
            "fulfillment_mode": "internal_digital",
            "availability_verified": True,
            "availability_verification_reference": "repo-asset-v1",
            "availability_scope": "worldwide",
            "available_countries": [],
            "excluded_countries": [],
            "pricing_verified": True,
            "pricing_verification_reference": "existing-price-record",
            "pricing_review_reference": "published-catalog-record",
            "quality_passed": True,
            "rights_cleared": True,
        },
    )


def test_internal_digital_products_are_available_worldwide_without_supplier_offer():
    product = _internal_product()
    assert is_product_available(product, "WW")
    assert is_product_available(product, "DZ")
    assert is_product_available(product, "US")


def test_internal_digital_customer_view_uses_existing_published_price():
    view = customer_product_view(_internal_product())
    assert view["final_price_minor"] == 900
    assert view["price_basis"] == "all_in_final_price"
    assert view["currency"] == "USD"
    assert "pricing_verified" not in view


def test_worldwide_destination_is_a_valid_internal_scope_code():
    assert normalize_country_code("WW") == "WW"



def test_external_supplier_products_are_hidden_while_dispatch_is_paused(monkeypatch):
    monkeypatch.setattr(settings, "supplier_dispatch_enabled", False)
    product = SimpleNamespace(
        product_type="digital",
        product_metadata={
            "availability_verified": True,
            "availability_verification_reference": "supplier-evidence",
            "pricing_verified": True,
            "pricing_source_offer_id": "00000000-0000-4000-8000-000000000001",
            "pricing_verified_cost_reference": "supplier-cost",
            "availability_scope": "worldwide",
            "available_countries": [],
            "excluded_countries": [],
        },
    )
    assert not is_product_available(product, "WW")
