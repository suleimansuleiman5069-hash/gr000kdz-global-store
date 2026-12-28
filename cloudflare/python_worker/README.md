# GR000KdZ Cloudflare Python Worker

This is a new, isolated Worker. It does not replace or modify the existing
`gr000kdz-global-store` edge Worker or the legacy TypeScript/Container API.

## Runtime

- Python Workers with the `python_workers` compatibility flag.
- FastAPI through Cloudflare's ASGI adapter.
- PostgreSQL access through Hyperdrive and `asyncpg`.
- No SQLAlchemy dependency in this runtime.

## Current implementation boundary

Implemented:
- `GET /health`: process liveness only.
- `GET /ready`: Hyperdrive connection, dedicated role, schema and RLS gate.
- `GET /payments/status`: hard-disabled payment status.
- Unported paths return HTTP 501 rather than pretending to work.

Not implemented or activated:
- Customer catalog and order API.
- Telegram webhook.
- Payment capture, invoices or refunds.
- Supplier dispatch and digital delivery.
- Scheduled jobs.

## Database binding

Add a Hyperdrive binding named `HYPERDRIVE` to `wrangler.jsonc` only after
a dedicated `gr000kdz_app` login has been provisioned with a new high-entropy
credential and the Hyperdrive configuration has been created. Never use the
Supabase postgres owner or service-role credentials in this Worker.

The application role must be non-superuser, non-inheriting, non-replication,
non-BYPASSRLS, and must not belong to another role. The readiness endpoint
checks the expected role, required tables, RLS enablement and explicit policies.

## Local checks

```bash
uv sync --group dev
uv run ruff check src tests
uv run pytest -q
uv run pywrangler dev
```

Do not deploy until the database role and Hyperdrive binding are configured and
the readiness endpoint passes. A successful `/health` response is not proof
that the application is ready.
