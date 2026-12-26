from dataclasses import replace
from uuid import UUID

import pytest

from app.modules.fulfillment.guard import (
    FulfillmentBlocked,
    FulfillmentEvidence,
    authorize_supplier_submission,
)


@pytest.fixture
def authorized_evidence() -> FulfillmentEvidence:
    return FulfillmentEvidence(
        order_id=UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
        supplier_offer_id=UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"),
        order_status="PAYMENT_CONFIRMED",
        payment_status="confirmed",
        payment_verified=True,
        payment_provider_reference="provider-payment-123",
        payments_enabled=True,
        fulfillment_enabled=True,
        supplier_active=True,
        settlement_terms_documented=True,
        offer_verified=True,
        offer_expired=False,
        destination_covered=True,
    )


def test_authorized_submission_returns_stable_idempotency_key(authorized_evidence):
    first = authorize_supplier_submission(authorized_evidence)
    second = authorize_supplier_submission(authorized_evidence)
    assert first == second
    assert len(first) == 64


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("payments_enabled", False, "payments_disabled"),
        ("fulfillment_enabled", False, "fulfillment_disabled"),
        ("order_status", "PAYMENT_PENDING", "order_not_payment_confirmed"),
        ("payment_status", "pending", "payment_not_confirmed"),
        ("payment_verified", False, "payment_evidence_not_verified"),
        ("payment_provider_reference", None, "payment_reference_missing"),
        ("supplier_active", False, "supplier_inactive"),
        ("settlement_terms_documented", False, "supplier_terms_missing"),
        ("offer_verified", False, "supplier_offer_unverified"),
        ("offer_expired", True, "supplier_offer_expired"),
        ("destination_covered", False, "destination_not_covered"),
    ],
)
def test_every_release_gate_fails_closed(authorized_evidence, field, value, reason):
    evidence = replace(authorized_evidence, **{field: value})
    with pytest.raises(FulfillmentBlocked) as exc:
        authorize_supplier_submission(evidence)
    assert exc.value.reason_code == reason


def test_idempotency_key_is_scoped_to_order_and_supplier_offer(authorized_evidence):
    original = authorize_supplier_submission(authorized_evidence)
    different_offer = replace(
        authorized_evidence,
        supplier_offer_id=UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc"),
    )
    assert authorize_supplier_submission(different_offer) != original
