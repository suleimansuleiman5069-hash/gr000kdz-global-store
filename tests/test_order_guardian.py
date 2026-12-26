import pytest

from app.core.order_guardian import (
    InvalidOrderTransition,
    OrderStatus,
    OrderTransitionAuthorizationError,
    validate_order_transition,
)


def test_happy_path_requires_explicit_trust_evidence() -> None:
    status = validate_order_transition(OrderStatus.CREATED, OrderStatus.PRICE_VALIDATED)
    status = validate_order_transition(status, OrderStatus.PAYMENT_PENDING)
    with pytest.raises(OrderTransitionAuthorizationError):
        validate_order_transition(status, OrderStatus.PAYMENT_CONFIRMED)
    status = validate_order_transition(
        status, OrderStatus.PAYMENT_CONFIRMED, payment_verified=True
    )
    with pytest.raises(OrderTransitionAuthorizationError):
        validate_order_transition(status, OrderStatus.SUPPLIER_SUBMITTED)
    status = validate_order_transition(
        status, OrderStatus.SUPPLIER_SUBMITTED, supplier_authorized=True
    )
    status = validate_order_transition(status, OrderStatus.PROCESSING)
    with pytest.raises(OrderTransitionAuthorizationError):
        validate_order_transition(status, OrderStatus.COMPLETED)
    status = validate_order_transition(
        status, OrderStatus.COMPLETED, completion_verified=True
    )
    assert status is OrderStatus.COMPLETED


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (OrderStatus.CREATED, OrderStatus.PAYMENT_PENDING),
        (OrderStatus.PRICE_VALIDATED, OrderStatus.PAYMENT_CONFIRMED),
        (OrderStatus.PAYMENT_PENDING, OrderStatus.SUPPLIER_SUBMITTED),
        (OrderStatus.REFUNDED, OrderStatus.REFUND_PENDING),
        (OrderStatus.REFUNDED, OrderStatus.COMPLETED),
        (OrderStatus.FAILED, OrderStatus.PROCESSING),
    ],
)
def test_invalid_transitions_are_rejected(source: OrderStatus, target: OrderStatus) -> None:
    with pytest.raises(InvalidOrderTransition):
        validate_order_transition(
            source,
            target,
            payment_verified=True,
            supplier_authorized=True,
            completion_verified=True,
            refund_authorized=True,
        )


def test_refund_requires_separate_authorization() -> None:
    with pytest.raises(OrderTransitionAuthorizationError):
        validate_order_transition(
            OrderStatus.PAYMENT_CONFIRMED, OrderStatus.REFUND_PENDING
        )
    assert (
        validate_order_transition(
            OrderStatus.PAYMENT_CONFIRMED,
            OrderStatus.REFUND_PENDING,
            refund_authorized=True,
        )
        is OrderStatus.REFUND_PENDING
    )


def test_failed_order_can_only_enter_authorized_refund_flow() -> None:
    with pytest.raises(OrderTransitionAuthorizationError):
        validate_order_transition(OrderStatus.FAILED, OrderStatus.REFUND_PENDING)
    assert validate_order_transition(
        OrderStatus.FAILED, OrderStatus.REFUND_PENDING, refund_authorized=True
    ) is OrderStatus.REFUND_PENDING



def test_new_order_initialization_uses_canonical_guardian_states() -> None:
    from app.core.order_guardian import initial_order_states

    assert initial_order_states() == (
        OrderStatus.CREATED,
        OrderStatus.PRICE_VALIDATED,
        OrderStatus.PAYMENT_PENDING,
    )



def test_completed_order_can_only_enter_authorized_refund_reconciliation() -> None:
    with pytest.raises(OrderTransitionAuthorizationError):
        validate_order_transition(
            OrderStatus.COMPLETED, OrderStatus.REFUND_PENDING
        )
    assert validate_order_transition(
        OrderStatus.COMPLETED,
        OrderStatus.REFUND_PENDING,
        refund_authorized=True,
    ) is OrderStatus.REFUND_PENDING


def test_payment_pending_order_can_enter_verified_refund_reconciliation() -> None:
    with pytest.raises(OrderTransitionAuthorizationError):
        validate_order_transition(
            OrderStatus.PAYMENT_PENDING, OrderStatus.REFUND_PENDING
        )
    assert validate_order_transition(
        OrderStatus.PAYMENT_PENDING,
        OrderStatus.REFUND_PENDING,
        refund_authorized=True,
    ) is OrderStatus.REFUND_PENDING
