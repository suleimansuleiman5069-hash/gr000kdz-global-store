from app.core.models import Order
from app.core.order_guardian import OrderStatus, initial_order_states


def test_order_links_to_minimal_telegram_identity() -> None:
    column = Order.__table__.c.telegram_id
    assert column.nullable is True
    assert {
        fk.target_fullname for fk in column.foreign_keys
    } == {"telegram_users.telegram_id"}


def test_order_idempotency_key_is_database_unique() -> None:
    assert Order.__table__.c.idempotency_key.unique is True


def test_telegram_order_lifecycle_stops_at_unpaid_payment_pending() -> None:
    states = initial_order_states()
    assert states == (
        OrderStatus.CREATED,
        OrderStatus.PRICE_VALIDATED,
        OrderStatus.PAYMENT_PENDING,
    )
    assert states[-1] is OrderStatus.PAYMENT_PENDING


def test_order_model_keeps_payment_and_fulfillment_states_explicit() -> None:
    status_constraint = next(
        constraint
        for constraint in Order.__table__.constraints
        if constraint.name == "orders_guardian_status_ck"
    )
    status_sql = str(status_constraint.sqltext)
    assert "PAYMENT_CONFIRMED" in status_sql
    assert "DIGITAL_DELIVERY_PENDING" in status_sql
    assert "SUPPLIER_SUBMITTED" in status_sql
