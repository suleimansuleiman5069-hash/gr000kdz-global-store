"""GR000KdZ's isolated Cloudflare Python Worker API.

This first release slice deliberately exposes liveness and fail-closed readiness only.
Customer, Telegram, payment, supplier and delivery routes are not enabled here.
"""
from __future__ import annotations

from typing import Any

import asyncpg
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

APP_VERSION = "0.1.0"
EXPECTED_ROLE = "gr000kdz_app"

REQUIRED_TABLES = (
    "products",
    "orders",
    "digital_assets",
    "telegram_users",
    "referrals",
    "loyalty_ledger_entries",
    "reward_redemptions",
    "agent_applications",
    "digital_delivery_outbox",
    "loyalty_monthly_notices",
    "supplier_offers",
)

app = FastAPI(
    title="GR000KdZ Global Store API",
    version=APP_VERSION,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


async def _database_readiness(env: Any) -> dict[str, Any]:
    """Verify the Hyperdrive connection and least-privilege database contract."""
    hyperdrive = getattr(env, "HYPERDRIVE", None)
    if hyperdrive is None:
        return {"ready": False, "reason": "database_binding_missing"}

    connection = None
    try:
        connection = await asyncpg.connect(
            host=hyperdrive.host,
            port=int(hyperdrive.port),
            user=hyperdrive.user,
            password=hyperdrive.password,
            database=hyperdrive.database,
            ssl=False,
            timeout=5,
            command_timeout=5,
        )
        row = await connection.fetchrow(
            """
            SELECT
              current_user AS role_name,
              current_database() AS database_name,
              r.rolcanlogin,
              NOT r.rolsuper AS not_superuser,
              NOT r.rolcreatedb AS cannot_create_database,
              NOT r.rolcreaterole AS cannot_create_role,
              NOT r.rolinherit AS no_role_inheritance,
              NOT r.rolbypassrls AS cannot_bypass_rls,
              NOT r.rolreplication AS not_replication_role,
              NOT has_schema_privilege(current_user, 'public', 'CREATE') AS no_public_create,
              NOT EXISTS (
                SELECT 1
                FROM pg_auth_members m
                JOIN pg_roles member_role ON member_role.oid = m.member
                WHERE member_role.rolname = current_user
              ) AS no_role_memberships,
              (
                SELECT count(*)
                FROM information_schema.tables
                WHERE table_schema = 'public'
                  AND table_name = ANY($1::text[])
              ) AS required_table_count,
              (
                SELECT count(*)
                FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public'
                  AND c.relkind = 'r'
                  AND c.relrowsecurity
                  AND c.relname = ANY(ARRAY[
                    'agent_applications', 'audit_events', 'digital_assets',
                    'digital_delivery_outbox', 'idempotency_records', 'ledger_accounts',
                    'ledger_entries', 'ledger_transactions', 'loyalty_ledger_entries',
                    'loyalty_monthly_notices', 'orders', 'products', 'referrals',
                    'reward_redemptions', 'suppliers', 'telegram_users', 'supplier_offers'
                  ])
              ) AS rls_table_count,
              (
                SELECT count(*)
                FROM pg_policies
                WHERE schemaname = 'public'
                  AND current_user = ANY(roles)
              ) AS app_policy_count
            FROM pg_roles r
            WHERE r.rolname = current_user
            """,
            list(REQUIRED_TABLES),
        )
        if row is None:
            return {"ready": False, "reason": "database_role_missing"}

        role_checks = (
            row["role_name"] == EXPECTED_ROLE,
            row["rolcanlogin"] is True,
            row["not_superuser"] is True,
            row["cannot_create_database"] is True,
            row["cannot_create_role"] is True,
            row["no_role_inheritance"] is True,
            row["cannot_bypass_rls"] is True,
            row["not_replication_role"] is True,
            row["no_public_create"] is True,
            row["no_role_memberships"] is True,
            row["required_table_count"] == len(REQUIRED_TABLES),
            row["rls_table_count"] == 17,
            row["app_policy_count"] == 17,
        )
        if not all(role_checks):
            return {"ready": False, "reason": "database_security_or_schema_gate_failed"}

        return {
            "ready": True,
            "database": "connected",
            "role": EXPECTED_ROLE,
        }
    except (asyncpg.PostgresError, OSError, TimeoutError, ValueError, TypeError):
        return {"ready": False, "reason": "database_connection_failed"}
    finally:
        if connection is not None:
            await connection.close()


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness only; does not imply database or application readiness."""
    return {
        "status": "ok",
        "service": "gr000kdz-global-store-python-api",
        "version": APP_VERSION,
    }


@app.get("/ready")
async def ready(request: Request) -> JSONResponse:
    """Fail closed until Hyperdrive, the app login and RLS/schema checks pass."""
    env = request.scope.get("env")
    result = await _database_readiness(env)
    if not result["ready"]:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "not_ready",
                "reason": result["reason"],
                "payments": "disabled",
                "telegram_webhook": "disabled",
                "supplier_dispatch": "paused",
                "digital_delivery": "disabled",
            },
        )
    return JSONResponse(
        {
            "status": "ready",
            "database": result["database"],
            "role": result["role"],
            "payments": "disabled",
            "telegram_webhook": "disabled",
            "supplier_dispatch": "paused",
            "digital_delivery": "disabled",
            "version": APP_VERSION,
        }
    )


@app.get("/payments/status")
async def payment_status() -> dict[str, Any]:
    """Payments are intentionally unavailable in this Worker release."""
    return {
        "status": "disabled",
        "checkout": "disabled",
        "payments_enabled": False,
    }


@app.api_route(
    "/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
)
async def unavailable_routes(path: str) -> JSONResponse:
    """Prevent unported legacy endpoints from appearing operational."""
    del path
    return JSONResponse(
        {
            "status": "not_implemented",
            "detail": "This Python Worker release exposes health and readiness only.",
        },
        status_code=501,
    )


try:
    from workers import asgi

    Default = asgi.entrypoint(app)
except ImportError:
    # Allows local unit tests to import the FastAPI application outside Workers.
    Default = None
