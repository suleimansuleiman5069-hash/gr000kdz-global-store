"""Double-entry journal templates for payment capture and refund evidence."""
# ruff: noqa: I001
from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ledger import LedgerLine
from app.core.ledger_service import post_ledger_transaction


PAYMENT_CLEARING_ACCOUNT = "ASSET:PAYMENT_CLEARING:NOWPAYMENTS"
UNFULFILLED_ORDERS_ACCOUNT = "LIABILITY:ORDERS:UNFULFILLED"
SALES_REVENUE_ACCOUNT = "REVENUE:SALES"


def payment_capture_lines(amount_minor: int, currency: str) -> list[LedgerLine]:
    if amount_minor <= 0:
        raise ValueError("Payment capture amount must be positive.")
    return [
        LedgerLine(PAYMENT_CLEARING_ACCOUNT, debit_minor=amount_minor, currency=currency),
        LedgerLine(UNFULFILLED_ORDERS_ACCOUNT, credit_minor=amount_minor, currency=currency),
    ]


def payment_refund_lines(amount_minor: int, currency: str) -> list[LedgerLine]:
    if amount_minor <= 0:
        raise ValueError("Payment refund amount must be positive.")
    return [
        LedgerLine(UNFULFILLED_ORDERS_ACCOUNT, debit_minor=amount_minor, currency=currency),
        LedgerLine(PAYMENT_CLEARING_ACCOUNT, credit_minor=amount_minor, currency=currency),
    ]


def fulfillment_revenue_lines(amount_minor: int, currency: str) -> list[LedgerLine]:
    if amount_minor <= 0:
        raise ValueError("Fulfillment amount must be positive.")
    return [
        LedgerLine(UNFULFILLED_ORDERS_ACCOUNT, debit_minor=amount_minor, currency=currency),
        LedgerLine(SALES_REVENUE_ACCOUNT, credit_minor=amount_minor, currency=currency),
    ]


async def post_payment_capture(
    session: AsyncSession, *, order_id: UUID, payment_id: str, amount_minor: int, currency: str
) -> dict[str, Any]:
    return await post_ledger_transaction(
        session,
        idempotency_key=f"payment-capture:nowpayments:{payment_id}",
        lines=payment_capture_lines(amount_minor, currency),
        description=f"NOWPayments capture for order {order_id}",
    )


async def post_payment_refund(
    session: AsyncSession, *, order_id: UUID, payment_id: str, amount_minor: int, currency: str
) -> dict[str, Any]:
    return await post_ledger_transaction(
        session,
        idempotency_key=f"payment-refund:nowpayments:{payment_id}",
        lines=payment_refund_lines(amount_minor, currency),
        description=f"NOWPayments refund reversal for order {order_id}",
    )


async def post_fulfillment_revenue(
    session: AsyncSession, *, order_id: UUID, amount_minor: int, currency: str
) -> dict[str, Any]:
    return await post_ledger_transaction(
        session,
        idempotency_key=f"order-fulfillment-revenue:{order_id}",
        lines=fulfillment_revenue_lines(amount_minor, currency),
        description=f"Recognize revenue for completed order {order_id}",
    )
