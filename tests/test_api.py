from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import jwt
from sqlalchemy.exc import SQLAlchemyError
from fastapi.testclient import TestClient

from app.core.config import Settings, settings
from app.main import app

client = TestClient(app)


def _auth_header(monkeypatch, *, role: str, subject: str) -> dict[str, str]:
    key = "ci-test-signing-key-with-at-least-32-characters"
    monkeypatch.setattr(settings, "jwt_signing_key", key)
    token = jwt.encode(
        {
            "sub": subject,
            "role": role,
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        key,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_reports_database_connected(monkeypatch) -> None:
    monkeypatch.setattr("app.main.database_is_ready", AsyncMock(return_value=True))
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "connected"}


def test_readiness_fails_closed_when_database_is_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.main.database_is_ready",
        AsyncMock(side_effect=SQLAlchemyError("database unavailable")),
    )
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "database": "unavailable"}


def test_render_postgres_url_is_normalized_for_asyncpg() -> None:
    configured = Settings(database_url="postgresql://user:pass@db.example:5432/store")
    assert configured.database_url == "postgresql+asyncpg://user:pass@db.example:5432/store"


def test_pricing_endpoint() -> None:
    response = client.post(
        "/pricing/calculate",
        json={
            "supplier_cost": "80",
            "shipping_cost": "10",
            "fees": "5",
            "payment_fee": "2.50",
            "fx_risk_reserve": "1.25",
            "refund_risk_reserve": "0.75",
            "platform_cost": "0.50",
            "minimum_profit_rate": "0.15",
        },
    )
    assert response.status_code == 200
    assert response.json()["sell_price"] == "115.00"
    assert response.json()["currency"] == "USD"
    assert response.json()["total_cost_usd"] == "100.00"
    assert response.json()["profit_valid"] is True


def test_pricing_rejects_unconverted_currency() -> None:
    response = client.post(
        "/pricing/calculate",
        json={
            "currency": "EUR",
            "supplier_cost": "10",
            "shipping_cost": "1",
        },
    )
    assert response.status_code == 422


def test_user_cannot_self_assign_privileged_role(monkeypatch) -> None:
    headers = _auth_header(monkeypatch, role="customer", subject="customer-123")
    response = client.post(
        "/users",
        json={"external_id": "customer-123", "role": "operator"},
        headers=headers,
    )
    assert response.status_code == 422


def test_user_provisioning_requires_authenticated_identity() -> None:
    response = client.post("/users", json={"external_id": "customer-123"})
    assert response.status_code == 401


def test_customer_can_only_provision_own_identity(monkeypatch) -> None:
    headers = _auth_header(monkeypatch, role="customer", subject="customer-123")
    response = client.post(
        "/users",
        json={"external_id": "customer-123"},
        headers=headers,
    )
    assert response.status_code == 501
    assert response.json()["detail"].startswith("User provisioning is disabled")


def test_customer_cannot_provision_another_identity(monkeypatch) -> None:
    headers = _auth_header(monkeypatch, role="customer", subject="customer-123")
    response = client.post(
        "/users",
        json={"external_id": "someone-else"},
        headers=headers,
    )
    assert response.status_code == 403


def test_customer_cannot_manage_products(monkeypatch) -> None:
    headers = _auth_header(monkeypatch, role="customer", subject="customer-123")
    response = client.post(
        "/products",
        json={"sku": "SKU-1", "name": "Example", "supplier_id": "hidden"},
        headers=headers,
    )
    assert response.status_code == 403


def test_supplier_directory_is_not_public() -> None:
    response = client.get("/suppliers")
    assert response.status_code == 401


def test_payment_is_not_activated() -> None:
    response = client.post("/payments/checkout")
    assert response.status_code == 501


def test_shipping_is_not_activated() -> None:
    response = client.post("/shipping/shipments")
    assert response.status_code == 501

def test_customer_order_creation_fails_closed(monkeypatch) -> None:
    headers = _auth_header(monkeypatch, role="customer", subject="customer-123")
    response = client.post(
        "/orders",
        json={
            "idempotency_key": "order-key-00000001",
            "product_sku": "SKU-1",
            "destination_country": "DZ",
        },
        headers=headers,
    )
    assert response.status_code == 501


def test_ledger_validation_does_not_claim_durable_posting() -> None:
    response = client.post(
        "/accounting/ledger/validate",
        json={
            "lines": [
                {"account_code": "cash", "debit_minor": 1000, "credit_minor": 0, "currency": "USD"},
                {"account_code": "sales", "debit_minor": 0, "credit_minor": 1000, "currency": "USD"},
            ]
        },
    )
    assert response.status_code == 200
    assert response.json()["status"] == "validated_not_posted"
    assert response.json()["posting_status"] == "not_posted"
    assert "transaction_id" not in response.json()

def test_admin_commerce_writes_fail_closed_until_persistence(monkeypatch) -> None:
    headers = _auth_header(monkeypatch, role="admin", subject="admin-1")
    requests = [
        (
            "/products",
            {"sku": "SKU-1", "name": "Item", "supplier_id": "supplier-1"},
        ),
        (
            "/suppliers",
            {
                "supplier_id": "supplier-1",
                "name": "Supplier",
                "settlement_terms_documented": True,
            },
        ),
        ("/countries", {"code": "DZ", "name": "Algeria"}),
        ("/coverage", {"supplier_id": "supplier-1", "country_code": "DZ"}),
    ]

    for path, payload in requests:
        response = client.post(path, json=payload, headers=headers)
        assert response.status_code == 501, path

    supplier_list = client.get("/suppliers", headers=headers)
    assert supplier_list.status_code == 501
