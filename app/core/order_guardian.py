"""Order Guardian domain rules.

This module validates state transitions only. It performs no payment,
supplier submission, refund, or fulfillment side effects.
"""

from enum import StrEnum


class OrderStatus(StrEnum):
    CREATED = "CREATED"
    PRICE_VALIDATED = "PRICE_VALIDATED"
    PAYMENT_PENDING = "PAYMENT_PENDING"
    PAYMENT_CONFIRMED = "PAYMENT_CONFIRMED"
    DIGITAL_DELIVERY_PENDING = "DIGITAL_DELIVERY_PENDING"
    SUPPLIER_SUBMITTED = "SUPPLIER_SUBMITTED"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    REFUND_PENDING = "REFUND_PENDING"
    REFUNDED = "REFUNDED"


class InvalidOrderTransition(ValueError):
    """Raised when an order transition is not part of the state machine."""


class OrderTransitionAuthorizationError(PermissionError):
    """Raised when a sensitive transition lacks its required verification."""


_ALLOWED_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.CREATED: frozenset({OrderStatus.PRICE_VALIDATED, OrderStatus.FAILED}),
    OrderStatus.PRICE_VALIDATED: frozenset({OrderStatus.PAYMENT_PENDING, OrderStatus.FAILED}),
    OrderStatus.PAYMENT_PENDING: frozenset({OrderStatus.PAYMENT_CONFIRMED, OrderStatus.FAILED, OrderStatus.REFUND_PENDING}),
    OrderStatus.PAYMENT_CONFIRMED: frozenset(
        {
            OrderStatus.DIGITAL_DELIVERY_PENDING,
            OrderStatus.SUPPLIER_SUBMITTED,
            OrderStatus.FAILED,
            OrderStatus.REFUND_PENDING,
        }
    ),
    OrderStatus.DIGITAL_DELIVERY_PENDING: frozenset(
        {OrderStatus.COMPLETED, OrderStatus.FAILED, OrderStatus.REFUND_PENDING}
    ),
    OrderStatus.SUPPLIER_SUBMITTED: frozenset(
        {OrderStatus.PROCESSING, OrderStatus.FAILED, OrderStatus.REFUND_PENDING}
    ),
    OrderStatus.PROCESSING: frozenset(
        {OrderStatus.COMPLETED, OrderStatus.FAILED, OrderStatus.REFUND_PENDING}
    ),
    OrderStatus.FAILED: frozenset({OrderStatus.REFUND_PENDING}),
    OrderStatus.REFUND_PENDING: frozenset({OrderStatus.REFUNDED}),
    OrderStatus.COMPLETED: frozenset({OrderStatus.REFUND_PENDING}),
    OrderStatus.REFUNDED: frozenset(),
}


def validate_order_transition(
    current: OrderStatus | str,
    target: OrderStatus | str,
    *,
    payment_verified: bool = False,
    supplier_authorized: bool = False,
    completion_verified: bool = False,
    digital_delivery_authorized: bool = False,
    refund_authorized: bool = False,
) -> OrderStatus:
    """Validate one transition and return its normalized target status.

    Sensitive transitions require explicit evidence flags from trusted
    internal adapters. This function never performs those external actions.
    """
    try:
        source_status = OrderStatus(current)
        target_status = OrderStatus(target)
    except ValueError as exc:
        raise InvalidOrderTransition("Unknown order status") from exc

    if target_status not in _ALLOWED_TRANSITIONS[source_status]:
        raise InvalidOrderTransition(
            f"Transition {source_status.value} -> {target_status.value} is not allowed"
        )

    if target_status is OrderStatus.PAYMENT_CONFIRMED and not payment_verified:
        raise OrderTransitionAuthorizationError(
            "Payment confirmation requires verified provider evidence"
        )
    if target_status is OrderStatus.DIGITAL_DELIVERY_PENDING and not digital_delivery_authorized:
        raise OrderTransitionAuthorizationError(
            "Digital delivery requires an eligible verified asset and an authorized delivery record"
        )
    if target_status is OrderStatus.SUPPLIER_SUBMITTED and not supplier_authorized:
        raise OrderTransitionAuthorizationError(
            "Supplier submission requires an approved supplier and authorized fulfillment"
        )
    if target_status is OrderStatus.COMPLETED and not completion_verified:
        raise OrderTransitionAuthorizationError(
            "Completion requires verified fulfillment evidence"
        )
    if target_status in {OrderStatus.REFUND_PENDING, OrderStatus.REFUNDED} and not refund_authorized:
        raise OrderTransitionAuthorizationError(
            "Refund transitions require separately authorized refund evidence"
        )

    return target_status



def initial_order_states() -> tuple[OrderStatus, OrderStatus, OrderStatus]:
    """Return the validated initial order lifecycle through PAYMENT_PENDING."""
    price_validated = validate_order_transition(
        OrderStatus.CREATED, OrderStatus.PRICE_VALIDATED
    )
    payment_pending = validate_order_transition(
        price_validated, OrderStatus.PAYMENT_PENDING
    )
    return OrderStatus.CREATED, price_validated, payment_pending
