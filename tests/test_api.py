from socket import gaierror
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.core.database import database_is_ready
from app.main import app

client = TestClient(app)


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == "0.7.0"


def test_ready_fails_closed_without_database(monkeypatch) -> None:
    monkeypatch.setattr("app.main.database_is_ready", AsyncMock(return_value=False))
    response = client.get("/ready")
    assert response.status_code == 503



async def test_database_readiness_fails_closed_on_dns_error(monkeypatch) -> None:
    class FailedConnection:
        async def __aenter__(self):
            raise gaierror("temporary DNS resolution failure")

        async def __aexit__(self, exc_type, exc, traceback):
            return None

    class FailedEngine:
        def connect(self):
            return FailedConnection()

    monkeypatch.setattr("app.core.database.get_engine", FailedEngine)
    assert await database_is_ready() is False


def test_pricing_endpoint() -> None:
    response = client.post(
        "/pricing/calculate",
        json={
            "supplier_cost": "80",
            "shipping_cost": "10",
            "fees": "5",
            "minimum_profit_rate": "0.15",
        },
    )
    assert response.status_code == 200
    assert response.json()["sell_price"] == "111.77"
    assert response.json()["profit_measure"] == "gross_margin_on_sell_price"


def test_payment_invoice_requires_admin_authentication() -> None:
    response = client.post(
        "/payments/invoice",
        json={"order_id": "00000000-0000-4000-8000-000000000001"},
    )
    assert response.status_code == 503


def test_shipping_is_not_activated() -> None:
    response = client.post("/shipping/shipments")
    assert response.status_code == 501


def test_supplier_admin_api_fails_closed_without_admin_secret() -> None:
    response = client.get("/suppliers")
    assert response.status_code == 404


def test_order_creation_requires_admin_authentication() -> None:
    response = client.post(
        "/orders",
        json={
            "idempotency_key": "test-idempotency-key-0001",
            "product_sku": "EDU-BINANCE-101",
            "destination_country": "DZ",
        },
    )
    assert response.status_code == 503


def test_ledger_posting_requires_admin_authentication() -> None:
    response = client.post(
        "/accounting/ledger/transactions",
        headers={"Idempotency-Key": "ledger-test-key"},
        json={
            "lines": [
                {"account_code": "cash", "debit_minor": 1000, "currency": "USD"},
                {"account_code": "sales", "credit_minor": 1000, "currency": "USD"},
            ]
        },
    )
    assert response.status_code == 503


def test_supplier_offer_registry_is_admin_only() -> None:
    response = client.post("/suppliers/offers", json={})
    assert response.status_code == 404


def test_supplier_activation_is_admin_only() -> None:
    response = client.put("/suppliers/SUP-01/activate", json={"activation_confirmed": True})
    assert response.status_code == 404


def test_product_publish_requires_admin_authentication() -> None:
    response = client.post("/products/SKU-001/publish", json={"publish_confirmed": True})
    assert response.status_code == 503


def test_supplier_deactivation_is_admin_only() -> None:
    response = client.put(
        "/suppliers/SUP-01/deactivate",
        json={"deactivation_confirmed": True, "reason": "contract review"},
    )
    assert response.status_code == 404


def test_supplier_offer_disable_is_admin_only() -> None:
    response = client.put(
        "/suppliers/offers/00000000-0000-0000-0000-000000000001/disable",
        json={"disable_confirmed": True, "reason": "supplier quality issue"},
    )
    assert response.status_code == 404


def test_refund_reconciliation_queue_requires_admin_authentication() -> None:
    response = client.get("/payments/admin/refunds")
    assert response.status_code == 503
