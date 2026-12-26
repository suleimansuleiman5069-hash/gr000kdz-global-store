"""Fail-closed authorization gates for external supplier fulfillment.

This module contains no network or payment side effects. A caller must supply
trusted evidence collected from persisted order, payment, supplier, and offer
records before a provider adapter can be invoked.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID


class FulfillmentBlocked(PermissionError):
    """Raised when a supplier submission does not satisfy every release gate."""

    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


@dataclass(frozen=True, slots=True)
class FulfillmentEvidence:
    order_id: UUID
    supplier_offer_id: UUID
    order_status: str
    payment_status: str
    payment_verified: bool
    payment_provider_reference: str | None
    payments_enabled: bool
    fulfillment_enabled: bool
    supplier_active: bool
    settlement_terms_documented: bool
    offer_verified: bool
    offer_expired: bool
    destination_covered: bool


def authorize_supplier_submission(evidence: FulfillmentEvidence) -> str:
    """Return a stable provider idempotency key only when every gate is satisfied.

    This is an authorization check, not a dispatch operation. The returned key
    must be persisted in a durable outbox before any provider network request.
    """
    checks = (
        (evidence.payments_enabled, "payments_disabled"),
        (evidence.fulfillment_enabled, "fulfillment_disabled"),
        (evidence.order_status == "PAYMENT_CONFIRMED", "order_not_payment_confirmed"),
        (evidence.payment_status == "confirmed", "payment_not_confirmed"),
        (evidence.payment_verified, "payment_evidence_not_verified"),
        (bool(evidence.payment_provider_reference), "payment_reference_missing"),
        (evidence.supplier_active, "supplier_inactive"),
        (evidence.settlement_terms_documented, "supplier_terms_missing"),
        (evidence.offer_verified, "supplier_offer_unverified"),
        (not evidence.offer_expired, "supplier_offer_expired"),
        (evidence.destination_covered, "destination_not_covered"),
    )
    for allowed, reason_code in checks:
        if not allowed:
            raise FulfillmentBlocked(reason_code)

    material = (
        f"gr000kdz:supplier-submit:v1:{evidence.order_id}:"
        f"{evidence.supplier_offer_id}"
    )
    return sha256(material.encode("utf-8")).hexdigest()
