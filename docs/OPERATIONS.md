# Operations — GR000KdZ Global Marketplace

## Current reality (2026-12-26)

- GitHub: `suleimansuleiman5069-hash/gr000kdz-global-store`
- Supabase project: `ejavyfmrtowqeasvlqca` — core tables created (products, suppliers, orders, ledger, audit, digital_assets)
- Cloudflare staging deployment scaffold is committed; no Worker or Container has been deployed yet.
- Shoprocket store exists and is not live.
- Payments and shipping endpoints intentionally return `501`.
- Telegram bot runtime remains optional and requires `TELEGRAM_BOT_TOKEN`.

## Health endpoints

- `GET /health` — liveness.
- `GET /ready` — readiness (payments/shipping flagged disabled).

## Ledger operations

- `POST /accounting/ledger/validate` validates only; it never writes.
- `POST /accounting/ledger/transactions` writes an internal balanced journal atomically and requires administrative authentication plus an `Idempotency-Key`.
- `GET /accounting/ledger/transactions/{transaction_id}` reads the persisted journal and requires administrative authentication.
- Each journal has an immutable header and immutable lines. The header stores the expected total, currency, and a hashed idempotency key.
- The immutable chart of accounts must be populated by an authorized administrator before journal posting. No account defaults are seeded.
- PostgreSQL deferred constraint triggers verify the complete journal at commit; row-level and truncate guards prevent mutation after posting.
- A separate PostgreSQL integration job applies Alembic migrations to an isolated CI database and tests idempotency, rollback, balance enforcement, account registration, RLS, and immutability. It also applies both production Supabase SQL migrations to a second isolated database.
- The production Supabase database has not been changed by this feature branch. The production SQL migrations are `supabase/migrations/20261226140000_ledger_posting_guards.sql` and `supabase/migrations/20261226150000_ledger_accounts.sql`; review and authorize them separately before enabling ledger posting.
- Production migration history is tracked by `supabase_migrations.schema_migrations`; ledger migrations were applied through the Supabase migration workflow on 2026-12-26. No `public.alembic_version` table exists. Do not run `alembic upgrade head` against production; Alembic remains for isolated/self-hosted databases and CI only.
- Production verification confirmed the three ledger tables exist, are empty, have RLS enabled, and `service_role` has only SELECT and INSERT privileges. No ledger postings or balances were created.

## Local run

```bash
cp .env.example .env
# set DATABASE_URL to an isolated PostgreSQL database
# set TEST_DATABASE_URL to the same isolated database for integration tests
docker compose up --build
```

## Production rollout gates

1. CI, dependency audit, and PostgreSQL integration tests pass on the release commit.
2. Review and authorize database migration execution against the intended environment.
3. A production PostgreSQL connection is configured in the backend secret manager.
4. `ADMIN_API_KEY` is provisioned outside source control.
5. CORS is set to the exact production frontend origin.
6. Database connectivity and readiness are verified from the deployed runtime.
7. Telegram and Cloudflare administrative connections are enabled by the owner before their deployment steps.
8. Payment-provider selection and activation remain a separate owner decision.

Never treat a GitHub commit or a successful container build as proof of production deployment.

## Forbidden without explicit authorization

- Live payment capture / payouts / refunds execution.
- Changing ledger balances outside balanced double-entry helpers.
- Applying production database migrations or releasing high-risk production changes.
- Publishing internal company infrastructure as sellable products.

## Cloudflare staging

- Deployment configuration: `wrangler.jsonc`, `cloudflare/src/index.ts`, and `docs/CLOUDFLARE_DEPLOYMENT.md`.
- Runtime: Cloudflare Worker gateway plus Cloudflare Container running the existing FastAPI Docker image. This avoids an unsupported async SQLAlchemy deployment on Python Workers.
- Staging deploy is manual and protected by `X-Staging-Key`; it requires a Workers Paid plan and the protected `cloudflare-staging` GitHub environment secrets.
- Telegram webhook code is present but the remote webhook is not registered. Long polling is not started by the Cloudflare API container.
- Existing Cloudflare Worker resources are not modified by this deployment scaffold.
