from decimal import Decimal

from app.core.supplier_matching import (
    SupplierOffer,
    composite_supplier_score,
    match_suppliers,
)


def test_match_filters_by_country() -> None:
    offers = [
        SupplierOffer("a", "DZ", 1000, 100, reliability_score=90),
        SupplierOffer("b", "US", 900, 100, reliability_score=99),
    ]
    matched = match_suppliers(offers, "DZ", Decimal("0.15"))
    assert len(matched) == 1
    assert matched[0].supplier_id == "a"


def test_composite_score_weights() -> None:
    high = SupplierOffer("h", "DZ", 1, 1, reliability_score=100, cost_score=100, speed_score=100, quality_score=100, coverage_score=100)
    low = SupplierOffer("l", "DZ", 1, 1, reliability_score=10, cost_score=10, speed_score=10, quality_score=10, coverage_score=10)
    assert composite_supplier_score(high) > composite_supplier_score(low)



def test_supplier_offer_requires_explicit_market_allowlist_and_usd_currency() -> None:
    import pytest
    from pydantic import ValidationError

    from app.modules.suppliers.router import SupplierOfferCreate

    payload = SupplierOfferCreate(
        supplier_code="SUP-01",
        product_sku="SKU-001",
        supplier_offer_code="OFFER-001",
        supplier_cost_minor=5000,
        shipping_cost_minor=500,
        mandatory_fees_minor=100,
        currency="USD",
        availability_scope="countries",
        available_countries=["dz", "fr"],
    )
    assert payload.currency == "USD"
    assert payload.available_countries == ["DZ", "FR"]
    with pytest.raises(ValidationError):
        SupplierOfferCreate(
            supplier_code="SUP-01",
            product_sku="SKU-001",
            supplier_offer_code="OFFER-EUR",
            supplier_cost_minor=5000,
            currency="EUR",
            availability_scope="countries",
            available_countries=["DZ"],
        )
    with pytest.raises(ValidationError):
        SupplierOfferCreate(
            supplier_code="SUP-01", product_sku="SKU-001",
            supplier_offer_code="OFFER-002", supplier_cost_minor=5000,
            currency="USD", availability_scope="countries", available_countries=[],
        )
    with pytest.raises(ValidationError):
        SupplierOfferCreate(
            supplier_code="SUP-01", product_sku="SKU-001",
            supplier_offer_code="OFFER-003", supplier_cost_minor=5000,
            currency="USD", availability_scope="worldwide", excluded_countries=["US"],
        )



def test_relative_cost_score_rewards_the_lowest_landed_cost() -> None:
    from app.core.supplier_matching import relative_cost_score

    assert relative_cost_score(800, 800, 1200) == 100.0
    assert relative_cost_score(1200, 800, 1200) == 0.0
    assert relative_cost_score(1000, 800, 1200) == 50.0
    assert relative_cost_score(900, 900, 900) == 100.0
