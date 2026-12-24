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
            "minimum_profit_rate": "0.15",
        },
    )
    assert response.status_code == 200
    assert response.json()["sell_price"] == "109.25"
    assert response.json()["profit_valid"] is True


def test_payment_is_not_activated() -> None:
    response = client.post("/payments/checkout")
    assert response.status_code == 501


def test_shipping_is_not_activated() -> None:
    response = client.post("/shipping/shipments")
    assert response.status_code == 501


def test_order_creation_fails_closed_until_payment_gate_exists() -> None:
    response = client.post(
        "/orders",
        json={
            "idempotency_key": "test-key",
            "product_sku": "SKU-1",
            "supplier_id": "supplier-1",
            "destination_country": "DZ",
        },
    )
    assert response.status_code == 501


def test_supplier_endpoints_do_not_claim_in_memory_success() -> None:
    created = client.post(
        "/suppliers",
        json={
            "supplier_id": "supplier-1",
            "name": "Example Supplier",
            "settlement_terms_documented": True,
        },
    )
    listed = client.get("/suppliers")
    assert created.status_code == 501
    assert listed.status_code == 501

def test_non_durable_resource_creation_fails_closed() -> None:
    cases = [
        ("/products", {"sku": "SKU-1", "name": "Item", "supplier_id": "supplier-1"}),
        ("/users", {"external_id": "external-1", "role": "customer"}),
        ("/countries", {"code": "DZ", "name": "Algeria"}),
        ("/coverage", {"supplier_id": "supplier-1", "country_code": "DZ"}),
    ]
    for path, payload in cases:
        response = client.post(path, json=payload)
        assert response.status_code == 501
