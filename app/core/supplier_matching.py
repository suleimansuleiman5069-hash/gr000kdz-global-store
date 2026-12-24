from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class FulfillmentModel(str, Enum):
    DIRECT_SHIPMENT = "direct_shipment"


@dataclass(frozen=True)
class SupplierOffer:
    supplier_id: str
    country_code: str
    base_cost_minor: int
    shipping_cost_minor: int
    active: bool = True
    fulfillment_model: FulfillmentModel = FulfillmentModel.DIRECT_SHIPMENT


def match_suppliers(
    offers: list[SupplierOffer],
    destination_country: str,
    minimum_profit_rate: Decimal,
) -> list[SupplierOffer]:
    del minimum_profit_rate
    return [
        offer
        for offer in offers
        if offer.active
        and offer.country_code.upper() == destination_country.upper()
        and offer.fulfillment_model == FulfillmentModel.DIRECT_SHIPMENT
    ]
