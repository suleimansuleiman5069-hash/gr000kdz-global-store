from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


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
    payload = response.json()
    assert payload["status"] == "validated_not_posted"
    assert payload["posting_status"] == "not_posted"
    assert "validation_id" in payload
    assert "transaction_id" not in payload
