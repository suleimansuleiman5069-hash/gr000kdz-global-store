from uuid import uuid4

from app.modules.admin.service import evaluate_abac_attributes


def test_abac_restricts_environment_country_resource_and_amount():
    user_id = uuid4()
    requester_id = uuid4()
    attributes = {
        "allowed_environments": ["staging"],
        "allowed_countries": ["DZ"],
        "allowed_resource_types": ["promo_code"],
        "max_approval_amount_minor": 5000,
    }
    context = {
        "environment": "staging",
        "country": "DZ",
        "resource_type": "promo_code",
        "amount_minor": 4500,
        "requester_id": str(requester_id),
    }
    assert evaluate_abac_attributes(attributes, user_id=user_id, permission_code="approvals.decide", context=context)
    assert not evaluate_abac_attributes(
        attributes, user_id=user_id, permission_code="approvals.decide",
        context={**context, "environment": "production"},
    )
    assert not evaluate_abac_attributes(
        attributes, user_id=user_id, permission_code="approvals.decide",
        context={**context, "country": "US"},
    )
    assert not evaluate_abac_attributes(
        attributes, user_id=user_id, permission_code="approvals.decide",
        context={**context, "amount_minor": 5001},
    )


def test_abac_never_allows_requester_to_approve_own_request():
    user_id = uuid4()
    assert not evaluate_abac_attributes(
        {},
        user_id=user_id,
        permission_code="approvals.decide",
        context={"requester_id": str(user_id)},
    )
