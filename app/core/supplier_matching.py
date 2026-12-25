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
    reliability_score: float = 50.0
    cost_score: float = 50.0
    speed_score: float = 50.0
    quality_score: float = 50.0
    coverage_score: float = 50.0


def composite_supplier_score(offer: SupplierOffer) -> float:
    """Weighted score: reliability 30%, cost 25%, speed 20%, quality 15%, coverage 10%."""
    return (
        offer.reliability_score * 0.30
        + offer.cost_score * 0.25
        + offer.speed_score * 0.20
        + offer.quality_score * 0.15
        + offer.coverage_score * 0.10
    )


def match_suppliers(
    offers: list[SupplierOffer],
    destination_country: str,
    minimum_profit_rate: Decimal,
) -> list[SupplierOffer]:
    del minimum_profit_rate
    matched = [
        offer
        for offer in offers
        if offer.active
        and offer.country_code.upper() == destination_country.upper()
        and offer.fulfillment_model == FulfillmentModel.DIRECT_SHIPMENT
    ]
    return sorted(matched, key=composite_supplier_score, reverse=True)
