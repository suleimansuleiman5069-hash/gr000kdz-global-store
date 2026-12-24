from decimal import Decimal

from app.core.supplier_matching import (
    FulfillmentModel,
    SupplierOffer,
    match_suppliers,
)


def test_only_active_direct_shipment_suppliers_match_country() -> None:
    offers = [
        SupplierOffer("one", "AE", 1000, 200),
        SupplierOffer("two", "SA", 900, 250),
        SupplierOffer(
            "three",
            "AE",
            950,
            220,
            active=False,
        ),
        SupplierOffer(
            "four",
            "AE",
            950,
            220,
            fulfillment_model=FulfillmentModel.DIRECT_SHIPMENT,
        ),
    ]

    matched = match_suppliers(offers, "ae", Decimal("0.15"))

    assert [offer.supplier_id for offer in matched] == ["one", "four"]
