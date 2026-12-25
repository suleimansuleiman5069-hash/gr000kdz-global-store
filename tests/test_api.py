from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_reports_database_available(monkeypatch) -> None:
    async def database_ready() -> bool:
        return True

    monkeypatch.setattr("app.main.database_ready", database_ready)
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "dependencies": {"database": "available"},
    }


def test_readiness_fails_closed_when_database_is_unavailable(monkeypatch) -> None:
    async def database_not_ready() -> bool:
        return False

    monkeypatch.setattr("app.main.database_ready", database_not_ready)
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "dependencies": {"database": "unavailable"},
    }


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


def test_payment_is_not_activated() -> None:
    response = client.post("/payments/checkout")
    assert response.status_code == 501


def test_shipping_is_not_activated() -> None:
    response = client.post("/shipping/shipments")
    assert response.status_code == 501
