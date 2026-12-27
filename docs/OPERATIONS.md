# Operations — GR000KdZ Global Marketplace

## Current reality (2026-12-26)

- GitHub: `suleimansuleiman5069-hash/gr000kdz-global-store`
- Supabase project: `ejavyfmrtowqeasvlqca` — core tables created (products, suppliers, orders, ledger, audit, digital_assets)
- Cloudflare deployment remains deferred by the owner.
- Shoprocket store exists and is not live.
- NOWPayments is non-custodial: its published refund policy says it cannot initiate a refund from merchant-held funds; a merchant must send the refund from its own wallet, and network fees may apply. The application therefore exposes reconciliation only and must not present the current queue as an automatic refund executor. See https://nowpayments.io/help/payments/common/refund-policy.
- NOWPayments invoice/IPN code is present, but checkout is fail-closed behind `PAYMENTS_ENABLED` and a code-controlled ledger-posting gate. Signed provider refund callbacks require exact invoice amount/currency and any previously recorded payment reference. They enter `REFUND_PENDING` even when the capture callback was missed, record whether capture evidence was locally known, and remain queued until a reversing journal is posted. The gate remains false because capture, delivery revenue recognition and refund reversals are not yet fully integrated with the immutable double-entry ledger. No default chart of accounts is seeded.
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
- A separate PostgreSQL integration job applies Alembic migrations to an isolated CI database and tests idempotency, rollback, balance enforcement, account registration, RLS, immutability, loyalty batching, and delivery concurrency. It also applies the Supabase SQL migrations to a second isolated PostgreSQL database.
- Read-only production verification on 2026-12-26 confirmed 11 entries in `supabase_migrations.schema_migrations`: `20261225143534`, `20261226125258`, `20261226143038`, `20261226143040`, `20261226143134`, `20261226191635`, `20261226191645`, `20261226191703`, `20261226193058`, `20261226193200`, and `20261226194057`. The production schema contains 16 public tables.
- This branch adds `supabase/migrations/20261226203000_loyalty_cycle_month_index.sql`; it has not been applied to production. The new readiness gate requires this index before the API can report ready.
- This branch also adds `supabase/migrations/20261226210000_monthly_notice_reviewed_retry.sql`; it has not been applied to production. Failed or ambiguous monthly expiry notices can be retried only through an admin action that records a reconciliation reference and explicit confirmation that Telegram did not deliver the original notice. Retries are blocked after the current month's expiry window closes.
- `supabase/migrations/20261226211000_monthly_notice_attempt_timestamp.sql` adds a last-attempt timestamp. An ambiguous `sending` notice cannot be requeued until at least 15 minutes have elapsed; this prevents a second administrator action from racing an active Telegram send.
- `supabase/migrations/20261226212000_digital_delivery_attempt_timestamp.sql` adds the same in-flight guard to document delivery. Requeueing a failed or ambiguous send requires a reconciliation reference and explicit confirmation that Telegram did not deliver the file. Paid internal-digital orders that lack an outbox row can be listed and reconciled through the admin API only after the stored payment-verification flag and asset checks pass.
- The delivery reconciliation API lists paid internal-digital orders that have no outbox record, then permits an administrator to re-run the asset gate and enqueue them. Existing outbox rows are never duplicated. Requeueing `failed` or stale `sending` records requires explicit non-delivery confirmation; active sends are protected by a 15-minute attempt timestamp guard.
- Rejected loyalty redemptions restore points to the original reservation's `cycle_month`, not the administrator's current month. If the reservation ledger entry is missing or inconsistent, the review fails closed and requires reconciliation rather than minting replacement points.
- Readiness verifies both new attempt-timestamp columns and checks that every published internal-digital product has a rights-cleared, quality-approved asset file packaged inside the container image.
- The `supplier_offers` table is not present in production. Its SQL migration exists in the repository but remains unapplied; this is consistent with supplier dispatch remaining paused. Apply and verify it before enabling supplier-backed catalog publication or dispatch.
- The dedicated `gr000kdz_app` login is not present in production. The manual setup script only hardens an already provisioned login; it intentionally cannot create a password or use a committed default. Provision `gr000kdz_app` separately through a trusted PostgreSQL session with a secret-manager-generated password, then run the script to apply `NOBYPASSRLS`, explicit RLS policies, and least-privilege grants. Update the production `DATABASE_URL` secret through the approved secret manager; never commit or send that password.
- No `public.alembic_version` table exists. Do not run `alembic upgrade head` against production; Alembic revisions are for isolated/self-hosted databases and CI only. Apply Supabase migrations through the approved Supabase migration workflow so migration history is recorded.
- Cloudflare deployment and Telegram webhook registration remain deferred. GitHub Actions currently fails before any job steps start (empty step lists and unavailable job logs); do not merge or deploy until the checks execute and pass.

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
8. NOWPayments checkout remains disabled until the payment provider is approved and capture, digital-delivery revenue recognition, refund handling and reversing journals are integrated with the double-entry ledger and tested. Provider secrets alone must never enable checkout.
9. Supplier API submission and fulfillment remain paused by owner decision.

Never treat a GitHub commit or a successful container build as proof of production deployment.

## Forbidden without explicit authorization

- Live payment capture / payouts / refunds execution.
- Changing ledger balances outside balanced double-entry helpers.
- Applying production database migrations or releasing high-risk production changes.
- Publishing internal company infrastructure as sellable products.


## Database privilege verification

- RLS is enabled on the 16 current public application tables. Read-only production inspection found no RLS policies yet; public, anon and authenticated table privileges are revoked.
- Until the dedicated application role is provisioned, the runtime must not be treated as production-ready. The release readiness query now requires `current_user = 'gr000kdz_app'`, `NOBYPASSRLS`, `NOINHERIT`, no superuser/database/role-creation privileges, and the monthly-cycle index.
- The role setup script creates explicit policies for the backend role while SQL grants keep audit events and financial/loyalty ledgers SELECT/INSERT only. Operational tables permit only the required SELECT/INSERT/UPDATE privileges; DELETE remains revoked.
- The role setup script contains assertions that fail if RLS bypass is enabled, the 16 policies are not present, or forbidden UPDATE/DELETE privileges are granted.
- Recheck these grants and policies after any schema or role migration; do not grant broad ALL privileges or BYPASSRLS to the application role or service_role.
