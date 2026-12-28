from app.modules.integrations.models import (
    IntegrationProvider,
    IntegrationProviderConfigVersion,
    IntegrationSecret,
    IntegrationTestRun,
)


def test_provider_registry_tables_are_registered():
    assert {
        IntegrationProvider.__tablename__,
        IntegrationSecret.__tablename__,
        IntegrationProviderConfigVersion.__tablename__,
        IntegrationTestRun.__tablename__,
    } == {"integration_providers", "integration_secrets", "integration_test_runs", "integration_provider_config_versions"}


def test_secret_table_stores_ciphertext_not_plaintext_value():
    columns = set(IntegrationSecret.__table__.columns.keys())
    assert "ciphertext" in columns
    assert "secret_value" not in columns
    assert {"created_by", "updated_by", "ciphertext"}.issubset(columns)
    assert "ai" in str(IntegrationProvider.__table__.constraints)
