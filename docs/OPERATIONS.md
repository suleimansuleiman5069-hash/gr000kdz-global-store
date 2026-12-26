# Operations — GR000KdZ Global Marketplace

## Current reality (2026-12-26)

- GitHub: `suleimansuleiman5069-hash/gr000kdz-global-store`
- Supabase project: `ejavyfmrtowqeasvlqca` — core tables created (products, suppliers, orders, ledger, audit, digital_assets)
- Cloudflare account connected — deployment remains deferred by the owner.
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
- The PostgreSQL hardening migration enforces one-sided positive lines, balanced transaction totals at commit, and append-only ledger rows.
- The migration is not applied to the production Supabase database by this feature branch. Review and authorize it separately before enabling the new posting route against production.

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
