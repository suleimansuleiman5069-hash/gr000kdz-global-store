from app.modules.integrations.models import (
    IntegrationProvider,
    IntegrationSecret,
    IntegrationTestRun,
)


def test_provider_registry_tables_are_registered():
    assert {
        IntegrationProvider.__tablename__,
        IntegrationSecret.__tablename__,
        IntegrationTestRun.__tablename__,
    } == {"integration_providers", "integration_secrets", "integration_test_runs"}


def test_secret_table_stores_ciphertext_not_plaintext_value():
    columns = set(IntegrationSecret.__table__.columns.keys())
    assert "ciphertext" in columns
    assert "secret_value" not in columns
