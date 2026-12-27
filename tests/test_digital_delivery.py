import pytest

from app.core.order_guardian import (
    OrderStatus,
    OrderTransitionAuthorizationError,
    validate_order_transition,
)
from app.modules.digital_delivery.service import _asset_path


def test_internal_digital_delivery_requires_verified_asset_authorization():
    with pytest.raises(OrderTransitionAuthorizationError):
        validate_order_transition(
            OrderStatus.PAYMENT_CONFIRMED,
            OrderStatus.DIGITAL_DELIVERY_PENDING,
        )
    assert validate_order_transition(
        OrderStatus.PAYMENT_CONFIRMED,
        OrderStatus.DIGITAL_DELIVERY_PENDING,
        digital_delivery_authorized=True,
    ) is OrderStatus.DIGITAL_DELIVERY_PENDING


def test_digital_delivery_completion_requires_delivery_evidence():
    with pytest.raises(OrderTransitionAuthorizationError):
        validate_order_transition(
            OrderStatus.DIGITAL_DELIVERY_PENDING,
            OrderStatus.COMPLETED,
        )
    assert validate_order_transition(
        OrderStatus.DIGITAL_DELIVERY_PENDING,
        OrderStatus.COMPLETED,
        completion_verified=True,
    ) is OrderStatus.COMPLETED


def test_asset_path_is_confined_to_approved_directory():
    path = _asset_path("app/assets/digital/DIGITAL-LAUNCH-CHECKLIST-101.md")
    assert path.name == "DIGITAL-LAUNCH-CHECKLIST-101.md"
    with pytest.raises(ValueError):
        _asset_path("app/assets/digital/../../.env")
    with pytest.raises(ValueError):
        _asset_path("app/core/config.py")
