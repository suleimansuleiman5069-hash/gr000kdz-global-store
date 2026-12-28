import os

import pytest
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
                    SELECT name, to_regclass('public.' || name) IS NOT NULL AS present
                    FROM unnest(ARRAY[
                      'products', 'suppliers', 'orders', 'digital_assets',
                      'supplier_offers', 'telegram_users'
                    ]) AS tables(name)
                    """
                )
            )
            tables = {name: exists for name, exists in rows.all()}
            assert all(tables.values())

            order_columns = await connection.execute(
                text(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = 'orders'
                    """
                )
            )
            assert "telegram_id" in {row[0] for row in order_columns.all()}

            order_fk = await connection.execute(
                text(
                    """
                    SELECT conname
                    FROM pg_constraint
                    WHERE conrelid = 'public.orders'::regclass
                      AND conname = 'fk_orders_telegram_id_telegram_users'
                    """
                )
            )
            assert order_fk.scalar_one() == "fk_orders_telegram_id_telegram_users"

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

            indexes = await connection.execute(
                text(
                    """
                    SELECT indexname
                    FROM pg_indexes
                    WHERE schemaname = 'public'
                      AND indexname IN (
                        'ix_digital_delivery_telegram_id',
                        'ix_referrals_first_purchase_order_id',
                        'ix_reward_redemptions_order_id'
                      )
                    """
                )
            )
            assert {
                row[0] for row in indexes.all()
            } == {
                "ix_digital_delivery_telegram_id",
                "ix_referrals_first_purchase_order_id",
                "ix_reward_redemptions_order_id",
            }

            order_rls = await connection.execute(
                text(
                    """
                    SELECT relrowsecurity
                    FROM pg_class
                    WHERE oid = 'public.orders'::regclass
                    """
                )
            )
            assert order_rls.scalar_one() is True

            service_role_exists = await connection.execute(
                text("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='service_role')")
            )
            if service_role_exists.scalar_one():
                privileges = await connection.execute(
                    text(
                        """
                        SELECT c.relname,
                          has_table_privilege('service_role',c.oid,'SELECT') AS can_select,
                          has_table_privilege('service_role',c.oid,'UPDATE') AS can_update,
                          has_table_privilege('service_role',c.oid,'DELETE') AS can_delete
                        FROM pg_class c
                        JOIN pg_namespace n ON n.oid=c.relnamespace
                        WHERE n.nspname='public'
                          AND c.relname IN (
                            'audit_events','digital_assets','digital_delivery_outbox',
                            'idempotency_records','ledger_accounts','ledger_entries',
                            'ledger_transactions','loyalty_ledger_entries',
                            'loyalty_monthly_notices','orders','products','referrals',
                            'reward_redemptions','agent_applications','supplier_offers','suppliers','telegram_users'
                          )
                        """
                    )
                )
                privilege_map = {
                    row[0]: {"select": row[1], "update": row[2], "delete": row[3]}
                    for row in privileges.all()
                }
                assert privilege_map
                assert all(item["select"] for item in privilege_map.values())
                assert all(not item["delete"] for item in privilege_map.values())
                for append_only in (
                    "audit_events",
                    "ledger_accounts",
                    "ledger_entries",
                    "ledger_transactions",
                    "loyalty_ledger_entries",
                ):
                    assert privilege_map[append_only]["update"] is False

            app_role_exists = await connection.execute(
                text("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gr000kdz_app')")
            )
            if app_role_exists.scalar_one():
                app_role_privileges = await connection.execute(
                    text(
                        """
                        SELECT c.relname,
                          has_table_privilege('gr000kdz_app',c.oid,'SELECT') AS can_select,
                          has_table_privilege('gr000kdz_app',c.oid,'INSERT') AS can_insert,
                          has_table_privilege('gr000kdz_app',c.oid,'UPDATE') AS can_update,
                          has_table_privilege('gr000kdz_app',c.oid,'DELETE') AS can_delete
                        FROM pg_class c
                        JOIN pg_namespace n ON n.oid=c.relnamespace
                        WHERE n.nspname='public'
                          AND c.relname IN (
                            'audit_events','digital_assets','digital_delivery_outbox',
                            'idempotency_records','ledger_accounts','ledger_entries',
                            'ledger_transactions','loyalty_ledger_entries',
                            'loyalty_monthly_notices','orders','products','referrals',
                            'reward_redemptions','agent_applications','supplier_offers','suppliers','telegram_users'
                          )
                        """
                    )
                )
                app_privilege_map = {
                    row[0]: {"select": row[1], "insert": row[2], "update": row[3], "delete": row[4]}
                    for row in app_role_privileges.all()
                }
                assert len(app_privilege_map) == 17
                assert app_privilege_map["supplier_offers"]["select"] is True
                assert app_privilege_map["supplier_offers"]["insert"] is True
                assert app_privilege_map["supplier_offers"]["update"] is True
                assert app_privilege_map["supplier_offers"]["delete"] is False
                assert all(not item["delete"] for item in app_privilege_map.values())
                for append_only in (
                    "audit_events",
                    "ledger_accounts",
                    "ledger_entries",
                    "ledger_transactions",
                    "loyalty_ledger_entries",
                ):
                    assert app_privilege_map[append_only]["update"] is False
    finally:
        await engine.dispose()
