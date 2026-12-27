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


def _valid_database_row() -> dict:
    return {
        "role_name": "gr000kdz_app",
        "rolcanlogin": True,
        "not_superuser": True,
        "cannot_create_database": True,
        "cannot_create_role": True,
        "no_role_inheritance": True,
        "cannot_bypass_rls": True,
        "not_replication_role": True,
        "no_public_create": True,
        "no_role_memberships": True,
        "no_owned_tables": True,
        "required_table_count": len(main.REQUIRED_TABLES),
        "required_column_count": 9,
        "required_index_present": True,
        "rls_table_count": len(main.REQUIRED_RLS_TABLES),
        "app_policy_count": len(main.REQUIRED_RLS_TABLES),
        "critical_privileges_safe": True,
    }


def test_database_readiness_contract_accepts_only_expected_role_and_schema() -> None:
    assert main._readiness_contract_is_valid(_valid_database_row())


def test_database_readiness_contract_rejects_bypassrls() -> None:
    row = _valid_database_row()
    row["cannot_bypass_rls"] = False
    assert not main._readiness_contract_is_valid(row)


def test_database_readiness_contract_rejects_missing_rls_policy() -> None:
    row = _valid_database_row()
    row["app_policy_count"] -= 1
    assert not main._readiness_contract_is_valid(row)


def test_database_readiness_contract_rejects_inherited_role() -> None:
    row = _valid_database_row()
    row["no_role_memberships"] = False
    assert not main._readiness_contract_is_valid(row)
