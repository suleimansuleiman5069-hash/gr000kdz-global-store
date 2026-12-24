from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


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


def test_user_cannot_self_assign_privileged_role() -> None:
    response = client.post(
        "/users",
        json={"external_id": "customer-123", "role": "operator"},
    )
    assert response.status_code == 422


def test_public_user_provisioning_is_customer_only() -> None:
    response = client.post("/users", json={"external_id": "customer-123"})
    assert response.status_code == 201
    assert response.json()["role"] == "customer"


def test_payment_is_not_activated() -> None:
    response = client.post("/payments/checkout")
    assert response.status_code == 501


def test_shipping_is_not_activated() -> None:
    response = client.post("/shipping/shipments")
    assert response.status_code == 501
