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
