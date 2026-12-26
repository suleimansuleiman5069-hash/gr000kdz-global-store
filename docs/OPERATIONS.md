# Operations — GR000KdZ Global Marketplace

## Current reality (2026-12-26)

- GitHub: `suleimansuleiman5069-hash/gr000kdz-global-store`
- Supabase project: `ejavyfmrtowqeasvlqca` — core tables created (products, suppliers, orders, ledger, audit, digital_assets)
- Cloudflare deployment remains deferred by the owner.
- Shoprocket store exists and is not live.
- NOWPayments invoice/IPN integration is implemented behind `PAYMENTS_ENABLED` and required runtime secrets; shipping and supplier dispatch remain paused.
- Telegram supports authenticated webhook delivery through `TELEGRAM_BOT_TOKEN` and `TELEGRAM_WEBHOOK_SECRET`.

## Customer loyalty

- `/start ref_CODE` attributes a referral once; self-referrals and later attribution changes are rejected.
- Social follow evidence for X and Facebook is manually reviewed by an administrator; the application does not claim automated social verification.
- A normal referral earns 1 point after both social checks and the referred user's first fully confirmed purchase. An approved agent referral earns 10 points only after the first wholesale-eligible purchase.
- VIP levels are based on qualified referral counts: 200, 350, and 500; each grant lasts 60 days. No undocumented VIP discount percentages are promised.
- Points conversion: 1 point = $1.50 order discount (minimum $5 cash remains), 1 point = $1 programming credit, and 1 point = $0.90 USDT (minimum 30 points). Programming credit and USDT redemptions require admin review/manual fulfillment; no automatic payout is performed. Points are scoped to a UTC calendar month, reset at month change, and receive a multilingual reminder on the final day.

## Digital delivery

- Internal digital assets are served from the allow-listed `app/assets/digital/` directory and delivered as Telegram documents only after signed payment confirmation.
- Asset bytes are SHA-256 hashed before dispatch. A durable outbox records pending, sending, sent, and failed states. Ambiguous sends are not automatically repeated; an administrator must reconcile and requeue them.
- Cloudflare scheduled maintenance retries only pending deliveries and sends monthly points-expiry reminders. Supplier API dispatch remains paused.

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
- Production migration history is tracked by `supabase_migrations.schema_migrations` (existing versions: `20261225143534` and `20261226125258`). No `public.alembic_version` table exists. Do not run `alembic upgrade head` against production; the Alembic revision is for isolated/self-hosted databases and CI only.
- Before applying the Supabase SQL migration, re-check that `ledger_entries` contains no orphan transaction IDs, confirm the current table definitions and RLS/grants, then apply it through the Supabase migration workflow so the Supabase history is recorded. Verify the new header table, FK, constraints, triggers, RLS, and service-role grants afterward.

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
8. NOWPayments checkout remains disabled until `PAYMENTS_ENABLED=true` is explicitly set after callback, signed IPN, and price checks.
9. Supplier API submission and fulfillment remain paused by owner decision.

Never treat a GitHub commit or a successful container build as proof of production deployment.

## Forbidden without explicit authorization

- Live payment capture / payouts / refunds execution.
- Changing ledger balances outside balanced double-entry helpers.
- Applying production database migrations or releasing high-risk production changes.
- Publishing internal company infrastructure as sellable products.


## Database privilege verification

- RLS is enabled on the customer, loyalty, ledger, order and delivery tables; public, anon and authenticated roles have no direct table access.
- The application service role has no DELETE privilege on application tables.
- Audit events and both financial and loyalty ledgers are append-only for the service role (SELECT/INSERT only).
- Orders, products, digital assets, referrals, redemptions, agent applications, Telegram identities and delivery outbox allow only SELECT/INSERT/UPDATE as required.
- Recheck these grants after any schema or role migration; do not grant broad ALL privileges to service_role.
