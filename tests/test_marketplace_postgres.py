import os

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


@pytest.mark.asyncio
async def test_marketplace_migrations_create_core_tables_and_supplier_constraints() -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("TEST_DATABASE_URL is not configured")

    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            rows = await connection.execute(
                text(
                    """
                    SELECT name, to_regclass('public.' || name) IS NOT NULL AS exists
                    FROM unnest(ARRAY[
                      'products', 'suppliers', 'orders', 'digital_assets',
                      'supplier_offers', 'telegram_users'
                    ]) AS name
                    """
                )
            )
            tables = {name: exists for name, exists in rows.all()}
            assert all(tables.values())

            constraints = await connection.execute(
                text(
                    """
                    SELECT conname
                    FROM pg_constraint
                    WHERE conrelid = 'public.supplier_offers'::regclass
                    """
                )
            )
            constraint_names = {row[0] for row in constraints.all()}
            assert "supplier_offers_positive_costs_ck" in constraint_names
            assert "supplier_offers_currency_ck" in constraint_names
            assert "supplier_offers_availability_scope_ck" in constraint_names
            assert "supplier_offers_country_allowlist_ck" in constraint_names
            assert "uq_supplier_offer_code" in constraint_names

            rls = await connection.execute(
                text(
                    """
                    SELECT relrowsecurity
                    FROM pg_class
                    WHERE oid = 'public.supplier_offers'::regclass
                    """
                )
            )
            assert rls.scalar_one() is True
    finally:
        await engine.dispose()
