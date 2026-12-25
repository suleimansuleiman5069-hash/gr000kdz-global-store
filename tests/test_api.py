from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "version" in body


def test_ready() -> None:
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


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
    assert response.json()["sell_price"] == "109.25"


def test_order_create_validation() -> None:
    response = client.post(
        "/orders",
        json={
            "idempotency_key": "test-key-001",
            "product_sku": "SKU-DEMO-1",
            "destination_country": "dz",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "pending_supplier_acceptance"
    assert body["destination_country"] == "DZ"
    assert body["inventory_model"] == "zero_inventory"
    assert body["public_id"].startswith("ORD-")


def test_order_invalid_country() -> None:
    response = client.post(
        "/orders",
        json={
            "idempotency_key": "test-key-002",
            "product_sku": "SKU-DEMO-1",
            "destination_country": "D",
        },
    )
    assert response.status_code == 422


def test_payment_is_not_activated() -> None:
    response = client.post("/payments/checkout")
    assert response.status_code == 501


def test_refund_is_not_activated() -> None:
    response = client.post("/payments/refunds")
    assert response.status_code == 501


def test_shipping_is_not_activated() -> None:
    response = client.post("/shipping/shipments")
    assert response.status_code == 501
