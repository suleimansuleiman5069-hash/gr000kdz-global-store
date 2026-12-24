# Staging deployment configuration (Render + existing Supabase)

This Blueprint defines only the API web service and the Telegram polling worker. It deliberately does **not** create a database. Both services must use the existing, owner-authorized GR000KdZ Supabase database after its project identity, schema, migration history, and least-privilege connection have been verified.

## Provisioning boundary

Do not apply this Blueprint or approve paid services until the account owner explicitly approves the Render cost. Do not create a second database. The Supabase project is currently not visible in the connected Supabase account context, so the correct database URL and migration target are not yet verified.

When the correct project is visible and audited:
1. Create/use a dedicated least-privilege database role for this application. Do not use the Supabase service-role API key as a PostgreSQL password or expose any privileged key.
2. Obtain the Supabase PostgreSQL connection string for that dedicated role. Prefer the Supabase Session Pooler connection for long-running asyncpg clients when direct IPv6 connectivity is not available. Use the exact URI format supplied by Supabase; the application normalizes `postgres://` and `postgresql://` schemes to `postgresql+asyncpg://`.
3. Enter the same application database URI into the `DATABASE_URL` secret field for both Render services. It is marked `sync: false` so it is never committed to this repository.
4. Enter `TELEGRAM_BOT_TOKEN` in the worker's Render secret field.
5. Render generates `JWT_SIGNING_KEY` independently for each service. The API requires its own key for JWT verification. The worker loads settings but does not issue or verify API JWTs.
6. Add the two Render deploy-hook URLs to GitHub Repository Secrets as `RENDER_STAGING_API_DEPLOY_HOOK` and `RENDER_STAGING_BOT_DEPLOY_HOOK`.
7. Add the API HTTPS origin to GitHub Actions repository variables as `STAGING_API_BASE_URL`.

## Migration safety

The API pre-deploy migration command is intentionally omitted. The repository has one initial Alembic migration (`20261224_0001`) creating `audit_events`, `idempotency_records`, and `ledger_entries`. Do not run it against the delegated Supabase database until its existing tables, constraints, RLS, grants, and `alembic_version` state have been inspected and drift has been reconciled. A migration that collides with existing schema or data must not be force-applied.

## Deployment behavior

- CI runs lint, tests, local PostgreSQL migration checks, dependency audit, Bandit, Docker build, Trivy and a container smoke test.
- The Staging deploy job is restricted to successful push or manual dispatch on `codex/production-readiness-foundation`.
- It checks that `TELEGRAM_BOT_TOKEN` is present without printing it, validates the token with Telegram Bot API `getMe` without logging it, calls the two Render deploy hooks, then polls `/health/ready`.
- `/health/ready` executes a real PostgreSQL `SELECT 1`; the Telegram worker checks the same database at startup and during `/start`.
- The workflow does not create a database, run migrations on Supabase, deploy to Production, or enable payment/shipment operations.

## Required settings inventory

| Name | Storage | Classification | Status |
|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | GitHub Repository Secret and Render worker secret | Secret | Owner reports GitHub secret added; not yet verified by a completed workflow. Render copy is not verified. |
| `DATABASE_URL` | Render API and worker secret environment | Secret | Missing/unverified until correct Supabase project and least-privilege URI are established. |
| `JWT_SIGNING_KEY` | Render API and worker generated secret | Secret | Render can generate at Blueprint creation; not verified because services are not provisioned. |
| `RENDER_STAGING_API_DEPLOY_HOOK` | GitHub Repository Secret | Secret | Required after API service exists; not verified. |
| `RENDER_STAGING_BOT_DEPLOY_HOOK` | GitHub Repository Secret | Secret | Required after worker exists; not verified. |
| `STAGING_API_BASE_URL` | GitHub Actions repository variable | Variable | Required after API service exists; not verified. |
| `APP_ENV` | Render service environment | Variable | Blueprint sets `staging`. |
| `JWT_ISSUER` | Render service environment | Variable | Blueprint sets `gr000kdz-identity`. |
| `JWT_AUDIENCE` | Render service environment | Variable | Blueprint sets `gr000kdz-api`. |
| `MINIMUM_PROFIT_RATE` | Render API environment | Variable | Blueprint sets `0.15`. |
| `LOG_LEVEL` | Render service environment | Variable | Blueprint sets `INFO`. |
| `GITHUB_TOKEN` | GitHub Actions runtime | Ephemeral token | Automatically provided to the Gitleaks job; no user-created secret required. |

Payment-provider credentials (`NOWPAYMENTS_API_KEY`, `NOWPAYMENTS_IPN_SECRET`) are not used by current application code or workflows. The checkout endpoint returns HTTP 501. Do not create or add those credentials until payment integration is implemented, sandbox requirements are defined, and separately approved.

## Operational verification

Do not mark Staging or the bot live until:
1. Both Render services are running with successful deployments.
2. `/health/ready` returns HTTP 200 and `database: connected`.
3. The worker logs confirm polling started without repeated errors.
4. A real Telegram `/start` receives the database-connected response.
5. CI's `deploy-staging` job succeeds.
