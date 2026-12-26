import os

import asyncpg
import pytest


@pytest.fixture
def test_database_url() -> str:
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is only configured in the isolated migration job")
    return database_url.replace("postgresql+asyncpg://", "postgresql://", 1)


@pytest.mark.asyncio
async def test_ledger_account_code_foreign_key_has_valid_index(test_database_url: str) -> None:
    connection = await asyncpg.connect(test_database_url)
    try:
        indexed = await connection.fetchval(
            """
            SELECT EXISTS (
                SELECT 1
                  FROM pg_indexes
                 WHERE schemaname = 'public'
                   AND tablename = 'ledger_entries'
                   AND indexdef ILIKE '%(account_code)%'
            )
            """
        )
        assert indexed is True
    finally:
        await connection.close()


@pytest.mark.asyncio
async def test_ledger_tables_keep_least_privilege_acl_and_rls(test_database_url: str) -> None:
    connection = await asyncpg.connect(test_database_url)
    try:
        for table in ("ledger_transactions", "ledger_entries", "ledger_accounts"):
            row = await connection.fetchrow(
                """
                SELECT c.relrowsecurity AS rls,
                       has_table_privilege('anon', c.oid, 'SELECT') AS anon_select,
                       has_table_privilege('anon', c.oid, 'INSERT') AS anon_insert,
                       has_table_privilege('authenticated', c.oid, 'SELECT') AS auth_select,
                       has_table_privilege('authenticated', c.oid, 'INSERT') AS auth_insert,
                       has_table_privilege('service_role', c.oid, 'SELECT') AS service_select,
                       has_table_privilege('service_role', c.oid, 'INSERT') AS service_insert,
                       has_table_privilege('service_role', c.oid, 'UPDATE') AS service_update,
                       has_table_privilege('service_role', c.oid, 'DELETE') AS service_delete,
                       has_table_privilege('service_role', c.oid, 'TRUNCATE') AS service_truncate
                  FROM pg_class c
                  JOIN pg_namespace n ON n.oid = c.relnamespace
                 WHERE n.nspname = 'public' AND c.relname = $1
                """,
                table,
            )
            assert row is not None, f"Missing table: {table}"
            assert row["rls"] is True
            assert row["anon_select"] is False
            assert row["anon_insert"] is False
            assert row["auth_select"] is False
            assert row["auth_insert"] is False
            assert row["service_select"] is True
            assert row["service_insert"] is True
            assert row["service_update"] is False
            assert row["service_delete"] is False
            assert row["service_truncate"] is False
    finally:
        await connection.close()
