from fastapi.testclient import TestClient

from src import main


client = TestClient(main.app)


def test_health_is_liveness_only() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["service"] == "gr000kdz-global-store-python-api"


def test_payments_are_hard_disabled() -> None:
    response = client.get("/payments/status")
    assert response.status_code == 200
    assert response.json() == {
        "status": "disabled",
        "checkout": "disabled",
        "payments_enabled": False,
    }


def test_unported_routes_fail_closed() -> None:
    response = client.get("/catalog")
    assert response.status_code == 501
    assert response.json()["status"] == "not_implemented"


def test_readiness_fails_when_hyperdrive_is_not_bound(monkeypatch) -> None:
    async def no_database(_env):
        return {"ready": False, "reason": "database_binding_missing"}

    monkeypatch.setattr(main, "_database_readiness", no_database)
    response = client.get("/ready")
    assert response.status_code == 503
    body = response.json()["detail"]
    assert body["reason"] == "database_binding_missing"
    assert body["payments"] == "disabled"
    assert body["telegram_webhook"] == "disabled"
    assert body["supplier_dispatch"] == "paused"
    assert body["digital_delivery"] == "disabled"
