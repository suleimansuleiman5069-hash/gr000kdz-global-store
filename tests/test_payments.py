from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core import config
from app.core.config import settings
from app.modules.payments import service
from app.modules.payments.router import CreateInvoiceRequest


def test_verified_ledger_gate_does_not_bypass_global_payment_kill_switch(monkeypatch):
    monkeypatch.setattr(settings, "payments_enabled", False)
    assert config.PAYMENT_LEDGER_POSTING_IMPLEMENTED is True
    assert settings.payments_ready is False


def test_checkout_stays_disabled_until_double_entry_posting_is_enabled(monkeypatch):
    monkeypatch.setattr(settings, "payments_enabled", True)
    monkeypatch.setattr(config, "PAYMENT_LEDGER_POSTING_IMPLEMENTED", False)
    monkeypatch.setattr(settings, "nowpayments_api_key", "test-api-key")
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", "test-ipn-secret")
    monkeypatch.setattr(
        settings,
        "nowpayments_ipn_callback_url",
        "https://store.example/payments/ipn",
    )

    assert settings.payments_ready is False

    monkeypatch.setattr(config, "PAYMENT_LEDGER_POSTING_IMPLEMENTED", True)
    assert settings.payments_ready is True


def test_nowpayments_signature_uses_recursively_sorted_json(monkeypatch):
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", "test-ipn-secret")
    first = {
        "payment_status": "finished",
        "nested": {"z": 1, "a": "é"},
        "payment_id": 123,
    }
    reordered = {
        "payment_id": 123,
        "nested": {"a": "é", "z": 1},
        "payment_status": "finished",
    }
    signature = service.nowpayments_signature(first)
    assert signature == service.nowpayments_signature(reordered)
    assert service.verify_nowpayments_signature(reordered, signature)
    assert not service.verify_nowpayments_signature(
        {**reordered, "payment_status": "waiting"}, signature
    )


def test_signature_fails_closed_without_secret_or_header(monkeypatch):
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", None)
    assert service.nowpayments_signature({"payment_status": "finished"}) == ""
    assert not service.verify_nowpayments_signature({"payment_status": "finished"}, "abc")


def test_invoice_request_does_not_accept_client_supplied_amount():
    assert set(CreateInvoiceRequest.model_fields) == {"order_id"}


@pytest.mark.asyncio
async def test_ipn_rejects_invalid_signature_before_database_access(monkeypatch):
    monkeypatch.setattr(service, "get_active_nowpayments_runtime", AsyncMock(return_value=None))
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", "test-secret")
    session = AsyncMock()
    with pytest.raises(HTTPException) as exc:
        await service.process_nowpayments_ipn(
            session,
            payload={"payment_status": "finished"},
            signature="invalid",
        )
    assert exc.value.status_code == 401
    session.scalar.assert_not_awaited()


@pytest.mark.asyncio
async def test_ipn_confirms_only_finished_exact_amount_and_currency(monkeypatch):
    monkeypatch.setattr(service, "post_payment_capture", AsyncMock(return_value={"transaction_id": "ledger-capture-1"}))
    monkeypatch.setattr(service, "get_active_nowpayments_runtime", AsyncMock(return_value=None))
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", "test-secret")
    order = SimpleNamespace(
        id=uuid4(),
        telegram_id=None,
        product_sku="SKU-1",
        amount_minor=1234,
        currency="USD",
        status="PAYMENT_PENDING",
        payment_status="pending",
        order_metadata={
            "invoice_creation_state": "ready",
            "nowpayments_invoice_id": "invoice-1",
        },
    )
    session = AsyncMock()
    session.scalar.return_value = order
    payload = {
        "order_id": str(order.id),
        "invoice_id": "invoice-1",
        "payment_id": "payment-1",
        "payment_status": "finished",
        "price_amount": "12.34",
        "price_currency": "usd",
    }
    result = await service.process_nowpayments_ipn(
        session,
        payload=payload,
        signature=service.nowpayments_signature(payload),
    )
    assert result == {"status": "confirmed"}
    assert order.payment_status == "confirmed"
    assert order.status == "PAYMENT_CONFIRMED"
    assert order.order_metadata["payment_verified"] is True
    assert order.order_metadata["ledger_capture_transaction_id"] == "ledger-capture-1"
    service.post_payment_capture.assert_awaited_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_ipn_does_not_confirm_partial_payment(monkeypatch):
    monkeypatch.setattr(service, "get_active_nowpayments_runtime", AsyncMock(return_value=None))
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", "test-secret")
    order = SimpleNamespace(
        id=uuid4(),
        telegram_id=None,
        product_sku="SKU-1",
        amount_minor=1234,
        currency="USD",
        status="PAYMENT_PENDING",
        payment_status="pending",
        order_metadata={"invoice_creation_state": "ready"},
    )
    session = AsyncMock()
    session.scalar.return_value = order
    payload = {
        "order_id": str(order.id),
        "payment_id": "payment-1",
        "payment_status": "partially_paid",
        "price_amount": "12.34",
        "price_currency": "USD",
    }
    result = await service.process_nowpayments_ipn(
        session,
        payload=payload,
        signature=service.nowpayments_signature(payload),
    )
    assert result == {"status": "pending"}
    assert order.payment_status == "pending"
    assert order.status == "PAYMENT_PENDING"


@pytest.mark.asyncio
async def test_ipn_rejects_amount_mismatch(monkeypatch):
    monkeypatch.setattr(service, "get_active_nowpayments_runtime", AsyncMock(return_value=None))
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", "test-secret")
    order = SimpleNamespace(
        id=uuid4(),
        telegram_id=None,
        product_sku="SKU-1",
        amount_minor=1234,
        currency="USD",
        status="PAYMENT_PENDING",
        payment_status="pending",
        order_metadata={"invoice_creation_state": "ready"},
    )
    session = AsyncMock()
    session.scalar.return_value = order
    payload = {
        "order_id": str(order.id),
        "payment_id": "payment-1",
        "payment_status": "finished",
        "price_amount": "1.00",
        "price_currency": "USD",
    }
    with pytest.raises(HTTPException) as exc:
        await service.process_nowpayments_ipn(
            session,
            payload=payload,
            signature=service.nowpayments_signature(payload),
        )
    assert exc.value.status_code == 409
    assert order.payment_status == "pending"
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_invoice_amount_is_derived_from_persisted_order(monkeypatch):
    monkeypatch.setattr(service, "get_active_nowpayments_runtime", AsyncMock(return_value=None))
    monkeypatch.setattr(config, "PAYMENT_LEDGER_POSTING_IMPLEMENTED", True)
    monkeypatch.setattr(settings, "payments_enabled", True)
    monkeypatch.setattr(settings, "nowpayments_api_key", "test-api-key")
    monkeypatch.setattr(settings, "nowpayments_api_url", "https://api.nowpayments.io/v1")
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", "test-ipn-secret")
    monkeypatch.setattr(
        settings, "nowpayments_ipn_callback_url", "https://api.example.com/payments/ipn"
    )
    order = SimpleNamespace(
        id=uuid4(),
        telegram_id=123,
        product_sku="SKU-1",
        amount_minor=1234,
        currency="USD",
        payment_status="unpaid",
        status="PAYMENT_PENDING",
        order_metadata={},
    )
    session = AsyncMock()
    session.scalar.return_value = order
    posted = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"id": "invoice-1", "invoice_url": "https://nowpayments.io/payment/invoice-1"}

    class FakeClient:
        def __init__(self, timeout):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, *, headers, json):
            posted.update(json)
            return FakeResponse()

    monkeypatch.setattr(service.httpx, "AsyncClient", FakeClient)
    result = await service.create_invoice_for_order(
        session, order_id=order.id, telegram_id=123
    )
    assert posted["price_amount"] == 12.34
    assert posted["price_currency"] == "usd"
    assert posted["order_id"] == str(order.id)
    assert result["invoice_id"] == "invoice-1"
    assert order.payment_status == "pending"
    assert order.order_metadata["invoice_creation_state"] == "ready"
    assert session.commit.await_count == 2



def test_payment_configuration_rejects_untrusted_api_host(monkeypatch):
    monkeypatch.setattr(config, "PAYMENT_LEDGER_POSTING_IMPLEMENTED", True)
    monkeypatch.setattr(settings, "payments_enabled", True)
    monkeypatch.setattr(settings, "nowpayments_api_key", "test-api-key")
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", "test-ipn-secret")
    monkeypatch.setattr(
        settings, "nowpayments_ipn_callback_url", "https://api.example.com/payments/ipn"
    )
    monkeypatch.setattr(settings, "nowpayments_api_url", "https://attacker.example/v1")
    with pytest.raises(HTTPException) as exc:
        service._require_payment_configuration({
            "api_base_url": settings.nowpayments_api_url,
            "api_key": settings.nowpayments_api_key,
            "ipn_secret": settings.nowpayments_ipn_secret,
            "ipn_callback_url": settings.nowpayments_ipn_callback_url,
        })
    assert exc.value.status_code == 503


@pytest.mark.asyncio
async def test_duplicate_finished_ipn_revalidates_evidence_before_delivery_retry(monkeypatch):
    monkeypatch.setattr(service, "get_active_nowpayments_runtime", AsyncMock(return_value=None))
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", "test-secret")
    order = SimpleNamespace(
        id=uuid4(),
        telegram_id=123,
        product_sku="DIGITAL-1",
        amount_minor=1234,
        currency="USD",
        status="COMPLETED",
        payment_status="confirmed",
        order_metadata={
            "invoice_creation_state": "ready",
            "nowpayments_invoice_id": "invoice-1",
            "nowpayments_payment_id": "payment-1",
            "payment_verified": True,
        },
    )
    session = AsyncMock()
    session.scalar.return_value = order
    delivery = AsyncMock(return_value=True)
    monkeypatch.setattr(
        "app.modules.digital_delivery.service.deliver_pending_digital_order",
        delivery,
    )
    payload = {
        "order_id": str(order.id),
        "invoice_id": "invoice-1",
        "payment_id": "payment-1",
        "payment_status": "finished",
        "price_amount": "12.34",
        "price_currency": "USD",
    }

    result = await service.process_nowpayments_ipn(
        session,
        payload=payload,
        signature=service.nowpayments_signature(payload),
    )

    assert result == {"status": "duplicate"}
    delivery.assert_awaited_once_with(session, order_id=order.id)
    session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_duplicate_finished_ipn_rejects_amount_mismatch_before_delivery(monkeypatch):
    monkeypatch.setattr(service, "get_active_nowpayments_runtime", AsyncMock(return_value=None))
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", "test-secret")
    order = SimpleNamespace(
        id=uuid4(),
        telegram_id=123,
        product_sku="DIGITAL-1",
        amount_minor=1234,
        currency="USD",
        status="COMPLETED",
        payment_status="confirmed",
        order_metadata={
            "invoice_creation_state": "ready",
            "nowpayments_invoice_id": "invoice-1",
            "nowpayments_payment_id": "payment-1",
            "payment_verified": True,
        },
    )
    session = AsyncMock()
    session.scalar.return_value = order
    delivery = AsyncMock(return_value=True)
    monkeypatch.setattr(
        "app.modules.digital_delivery.service.deliver_pending_digital_order",
        delivery,
    )
    payload = {
        "order_id": str(order.id),
        "invoice_id": "invoice-1",
        "payment_id": "payment-1",
        "payment_status": "finished",
        "price_amount": "1.00",
        "price_currency": "USD",
    }

    with pytest.raises(HTTPException) as exc:
        await service.process_nowpayments_ipn(
            session,
            payload=payload,
            signature=service.nowpayments_signature(payload),
        )

    assert exc.value.status_code == 409
    delivery.assert_not_awaited()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_verified_provider_refund_after_completion_requires_ledger_reconciliation(monkeypatch):
    monkeypatch.setattr(service, "get_active_nowpayments_runtime", AsyncMock(return_value=None))
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", "test-secret")
    order = SimpleNamespace(
        id=uuid4(),
        telegram_id=123,
        product_sku="DIGITAL-1",
        amount_minor=1234,
        currency="USD",
        status="COMPLETED",
        payment_status="confirmed",
        order_metadata={
            "invoice_creation_state": "ready",
            "nowpayments_invoice_id": "invoice-1",
            "nowpayments_payment_id": "payment-1",
            "payment_verified": True,
            "ledger_capture_transaction_id": "ledger-capture-1",
        },
    )
    session = AsyncMock()
    session.scalar.return_value = order
    payload = {
        "order_id": str(order.id),
        "invoice_id": "invoice-1",
        "payment_id": "payment-1",
        "payment_status": "refunded",
        "price_amount": "12.34",
        "price_currency": "USD",
    }

    result = await service.process_nowpayments_ipn(
        session,
        payload=payload,
        signature=service.nowpayments_signature(payload),
    )

    assert result == {"status": "refund_reconciliation_required"}
    assert order.payment_status == "refunded"
    assert order.status == "REFUND_PENDING"
    assert order.order_metadata["nowpayments_refund_reconciliation_required"] is True
    assert session.commit.await_count == 1
    audit = next(
        item for item in session.add.call_args_list
        if getattr(item.args[0], "action", None) == "payment.refund_reconciliation_required"
    )
    assert audit.args[0].event_metadata["reversing_journal_posted"] is False


@pytest.mark.asyncio
async def test_duplicate_provider_refund_is_idempotent(monkeypatch):
    monkeypatch.setattr(service, "get_active_nowpayments_runtime", AsyncMock(return_value=None))
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", "test-secret")
    order = SimpleNamespace(
        id=uuid4(),
        telegram_id=123,
        product_sku="DIGITAL-1",
        amount_minor=1234,
        currency="USD",
        status="REFUND_PENDING",
        payment_status="refunded",
        order_metadata={
            "invoice_creation_state": "ready",
            "nowpayments_invoice_id": "invoice-1",
            "nowpayments_payment_id": "payment-1",
            "nowpayments_refund_reconciliation_required": True,
        },
    )
    session = AsyncMock()
    session.scalar.return_value = order
    payload = {
        "order_id": str(order.id),
        "invoice_id": "invoice-1",
        "payment_id": "payment-1",
        "payment_status": "refunded",
        "price_amount": "12.34",
        "price_currency": "USD",
    }

    result = await service.process_nowpayments_ipn(
        session,
        payload=payload,
        signature=service.nowpayments_signature(payload),
    )

    assert result == {"status": "duplicate"}
    session.commit.assert_not_awaited()
    session.add.assert_not_called()


@pytest.mark.asyncio
async def test_provider_refund_rejects_conflicting_payment_reference(monkeypatch):
    monkeypatch.setattr(service, "get_active_nowpayments_runtime", AsyncMock(return_value=None))
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", "test-secret")
    order = SimpleNamespace(
        id=uuid4(),
        telegram_id=123,
        product_sku="DIGITAL-1",
        amount_minor=1234,
        currency="USD",
        status="COMPLETED",
        payment_status="confirmed",
        order_metadata={
            "invoice_creation_state": "ready",
            "nowpayments_invoice_id": "invoice-1",
            "nowpayments_payment_id": "payment-original",
        },
    )
    session = AsyncMock()
    session.scalar.return_value = order
    payload = {
        "order_id": str(order.id),
        "invoice_id": "invoice-1",
        "payment_id": "payment-attacker",
        "payment_status": "refunded",
        "price_amount": "12.34",
        "price_currency": "USD",
    }

    with pytest.raises(HTTPException) as exc:
        await service.process_nowpayments_ipn(
            session,
            payload=payload,
            signature=service.nowpayments_signature(payload),
        )

    assert exc.value.status_code == 409
    assert order.status == "COMPLETED"
    assert order.payment_status == "confirmed"
    session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_signed_provider_refund_is_queued_when_capture_callback_was_missed(monkeypatch):
    monkeypatch.setattr(service, "get_active_nowpayments_runtime", AsyncMock(return_value=None))
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", "test-secret")
    order = SimpleNamespace(
        id=uuid4(),
        telegram_id=123,
        product_sku="DIGITAL-1",
        amount_minor=1234,
        currency="USD",
        status="PAYMENT_PENDING",
        payment_status="pending",
        order_metadata={
            "invoice_creation_state": "ready",
            "nowpayments_invoice_id": "invoice-1",
            "payment_provider": "nowpayments",
        },
    )
    session = AsyncMock()
    session.scalar.return_value = order
    payload = {
        "order_id": str(order.id),
        "invoice_id": "invoice-1",
        "payment_id": "payment-refunded",
        "payment_status": "refunded",
        "price_amount": "12.34",
        "price_currency": "USD",
    }

    result = await service.process_nowpayments_ipn(
        session,
        payload=payload,
        signature=service.nowpayments_signature(payload),
    )

    assert result == {"status": "refund_reconciliation_required"}
    assert order.status == "REFUND_PENDING"
    assert order.payment_status == "refunded"
    assert order.order_metadata["nowpayments_payment_id"] == "payment-refunded"
    assert order.order_metadata["nowpayments_refund_prior_capture_known"] is False
    audit = next(
        item for item in session.add.call_args_list
        if getattr(item.args[0], "action", None) == "payment.refund_reconciliation_required"
    )
    assert audit.args[0].event_metadata["prior_capture_known"] is False
    assert audit.args[0].event_metadata["reversing_journal_posted"] is False
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_verified_refund_before_fulfillment_posts_reversing_journal(monkeypatch):
    monkeypatch.setattr(settings, "nowpayments_ipn_secret", "test-secret")
    monkeypatch.setattr(service, "get_active_nowpayments_runtime", AsyncMock(return_value=None))
    refund_journal = AsyncMock(return_value={"transaction_id": "ledger-refund-1"})
    monkeypatch.setattr(service, "post_payment_refund", refund_journal)
    order = SimpleNamespace(
        id=uuid4(),
        telegram_id=None,
        product_sku="SKU-1",
        amount_minor=1234,
        currency="USD",
        status="PAYMENT_CONFIRMED",
        payment_status="confirmed",
        order_metadata={
            "invoice_creation_state": "ready",
            "nowpayments_invoice_id": "invoice-1",
            "nowpayments_payment_id": "payment-1",
            "payment_verified": True,
            "ledger_capture_transaction_id": "ledger-capture-1",
        },
    )
    session = AsyncMock()
    session.scalar.return_value = order
    payload = {
        "order_id": str(order.id),
        "invoice_id": "invoice-1",
        "payment_id": "payment-1",
        "payment_status": "refunded",
        "price_amount": "12.34",
        "price_currency": "USD",
    }
    result = await service.process_nowpayments_ipn(
        session, payload=payload, signature=service.nowpayments_signature(payload)
    )
    assert result == {"status": "refunded"}
    assert order.status == "REFUNDED"
    assert order.payment_status == "refunded"
    assert order.order_metadata["ledger_refund_transaction_id"] == "ledger-refund-1"
    refund_journal.assert_awaited_once()
    session.commit.assert_awaited_once()
