from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == "0.5.0"


def test_ready_fails_closed_without_database() -> None:
    response = client.get("/ready")
    assert response.status_code == 503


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
    assert response.json()["detail"]


def test_shipping_is_not_activated() -> None:
    response = client.post("/shipping/shipments")
    assert response.status_code == 501


def test_supplier_admin_api_fails_closed_without_admin_secret() -> None:
    response = client.get("/suppliers")
    assert response.status_code == 503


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
        headers={"Idempotency-Key": "ledger-api-test-key-0001"},
        json={
            "lines": [
                {"account_code": "cash", "debit_minor": 1000, "currency": "USD"},
                {"account_code": "sales", "credit_minor": 1000, "currency": "USD"},
            ]
        },
    )
    assert response.status_code == 503


def test_telegram_webhook_is_disabled_without_credentials(monkeypatch) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "telegram_bot_token", None)
    monkeypatch.setattr(settings, "telegram_webhook_secret", None)
    response = client.post("/webhooks/telegram", json={"update_id": 1})
    assert response.status_code == 503


def test_telegram_webhook_rejects_invalid_secret(monkeypatch) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "telegram_bot_token", "123456:fake-test-token")
    monkeypatch.setattr(settings, "telegram_webhook_secret", "A" * 40)
    response = client.post(
        "/webhooks/telegram",
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong-secret"},
        json={"update_id": 1},
    )
    assert response.status_code == 401
