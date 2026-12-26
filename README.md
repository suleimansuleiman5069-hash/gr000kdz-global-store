# GR000KdZ Global Marketplace

**Think Global. Lead Forward.**

Official repository: `suleimansuleiman5069-hash/gr000kdz-global-store`  
Production database: Supabase project `GR000KDZ_OFFICIAL` (`eu-central-1`).

## Current implementation status

- PostgreSQL-backed published product catalog.
- PostgreSQL-backed supplier records, restricted to administrative access.
- PostgreSQL-backed unpaid order creation with idempotency and audit event.
- PostgreSQL-backed digital product drafts with quality and rights gates.
- Persistent double-entry ledger with immutable transaction headers, chart-of-accounts registry, and journal lines.
- Ledger posting, idempotency, and audit logging execute in one database transaction.
- PostgreSQL deferred constraint triggers verify every journal against its header at commit.
- Ledger headers and entries are append-only; corrections must use reversing journal entries.
- Fail-closed administrative API authentication.
- CORS restricted to configured origins.
- Database-backed readiness check.
- Payments and shipping intentionally disabled.
- Cloudflare Worker + Container staging deployment configuration is included; no deployment has been executed yet.
- Telegram webhook delivery is implemented with secret-header validation but remains unregistered until Telegram credentials and endpoint approval are provided.

The ledger API records internal accounting journal entries only. It does not capture, transfer, settle, refund, or verify money. The production Supabase SQL migrations for ledger posting and accounts were applied on 2026-12-26. A follow-up migration revoked legacy table privileges and verified that `service_role` has only SELECT and INSERT on all three ledger tables. The tables are currently empty. The Alembic migration under `migrations/versions` is for isolated/self-hosted databases and CI, not the current Supabase production project.

The existing Cloudflare Worker is a separate deployed edge surface and is not modified by this project. The new staging gateway is named `gr000kdz-global-store-api-staging`; its deployment requires a protected Cloudflare environment and Workers Paid plan. See `docs/CLOUDFLARE_DEPLOYMENT.md`.

## Runtime configuration

Required for database-backed routes:

- `DATABASE_URL`: PostgreSQL connection string for the backend runtime.

Required to enable administrative writes:

- `ADMIN_API_KEY`: high-entropy secret stored only in the backend secret manager.

Optional bot runtime:

- `TELEGRAM_BOT_TOKEN`: server-side only.
- `TELEGRAM_WEBHOOK_SECRET`: required with the bot token to enable authenticated webhook delivery; use 32–256 characters from letters, digits, `_`, and `-`.

Set `CORS_ALLOWED_ORIGINS` to exact trusted frontend origins. Do not use wildcard origins in production.

## Local development

```bash
cp .env.example .env
pip install -e ".[dev]"
ruff check app tests migrations
pytest -q
```

## Ledger API

- `POST /accounting/ledger/accounts`: registers an immutable ledger account; requires `X-Admin-Key`.
- `GET /accounting/ledger/accounts`: lists registered accounts; requires `X-Admin-Key`.
- `POST /accounting/ledger/validate`: validates a journal without writing it.
- `POST /accounting/ledger/transactions`: posts a balanced journal atomically; requires `X-Admin-Key` and `Idempotency-Key`.
- `GET /accounting/ledger/transactions/{transaction_id}`: reads a posted journal; requires `X-Admin-Key`.

Accounts must be explicitly registered before posting; no chart-of-accounts defaults are seeded. Account codes, account type, and normal balance are immutable. Amounts are integer minor units. Every line must reference a registered account and contain exactly one positive debit or credit; all lines in a transaction must use one currency. A transaction header stores the hashed idempotency key, request fingerprint, currency, and expected total. A reused idempotency key with different input returns a conflict. Database-level deferred validation and append-only guards are introduced by `migrations/versions/20261226_0002_ledger_posting_guards.py`.

## Safety boundaries

- Checkout, invoice creation, payment verification, refunds, and fulfillment are disabled.
- Creating an order records an unpaid `pending_payment` order only.
- Supplier records are not exposed through the public catalog.
- Ledger postings are internal accounting records and do not represent verified settlement or revenue.
- No real revenue is recognized without verified settlement.
- Do not put credentials in source files, commits, logs, or client-side code.

See `docs/DEPLOYMENT.md`, `docs/SECURITY.md`, and `docs/SECRETS.md`.
