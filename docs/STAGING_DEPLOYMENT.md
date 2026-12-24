# Staging architecture and configuration

## Provider-neutral deployment boundary

The application is designed to run as two independently deployable processes:

- **API:** FastAPI served by Uvicorn, with the container listening on the port supplied by the hosting platform.
- **Telegram worker:** a long-running polling process started with `python -m app.telegram_bot`.

GitHub Actions is the CI/CD control plane. It runs linting, tests, migration checks against an ephemeral CI-only PostgreSQL service, dependency/security audits, container build and smoke tests. It is not a persistent application host: it does not keep the API or Telegram worker running after a workflow finishes.

No hosting provider is selected or mandatory. The deploy adapter must be added only after the owner chooses a provider and approves any cost. Until then, the workflow performs validation only; it must not call provider-specific deploy hooks or create hosting resources.

## Database boundary — existing Supabase only

The application uses SQLAlchemy/asyncpg through `DATABASE_URL`. The intended value is the connection URI for the owner's existing GR000KdZ Supabase project, using a dedicated least-privilege PostgreSQL role.

- Do not create, provision, or migrate to another persistent PostgreSQL database.
- Do not use a Supabase service-role API key as a PostgreSQL password.
- Prefer a Supplied Supabase connection option compatible with the runtime network and asyncpg; use the exact URI shown by the Supabase dashboard.
- The Supabase project identity, schema, RLS, grants, and Alembic history must be inspected before any migration is applied.
- The migration chain creates audit/idempotency records, ledger transactions and entries, supplier/category/product catalog tables, PostgreSQL double-entry balance and immutability triggers, and enables RLS on protected tables. It must not be applied to the existing Supabase project until schema drift, existing RLS policies, grants, ownership and Alembic history are reviewed.
- The CI PostgreSQL service is temporary, isolated to one GitHub Actions job, populated only with test data, and destroyed when that job ends. It is not a second hosted database and is never configured with Supabase credentials.

The connected Supabase integration has not yet exposed a project identifiable as GR000KdZ Global Store. Therefore the production database connection remains unverified; no Supabase query or migration has been run.

## Configuration separation

### Application settings

| Variable | Classification | Purpose |
|---|---|---|
| `APP_ENV` | Non-secret | `development`, `test`, `staging`, or `production` |
| `JWT_SIGNING_KEY` | Secret | Signing and verification key; use a unique random value per environment |
| `JWT_ISSUER` | Non-secret | JWT issuer |
| `JWT_AUDIENCE` | Non-secret | JWT audience |
| `MINIMUM_PROFIT_RATE` | Non-secret | Business pricing threshold |
| `LOG_LEVEL` | Non-secret | Application log level |

### Database settings

| Variable | Classification | Storage |
|---|---|---|
| `DATABASE_URL` | Secret | Hosting platform's API and worker environment; sourced only from the existing Supabase project |

The database URI is independent of the hosting provider. Moving the API or worker must not require creating or replacing the database.

### Worker settings

| Variable | Classification | Storage |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Secret | Hosting platform's worker environment; GitHub Actions secret only if a future CI check explicitly needs it |

### Hosting-provider settings

These are not application database settings and must not be added until a provider is selected:

- service/worker identifiers and region;
- container start commands and health-check path;
- runtime port (normally injected by the host);
- provider deployment credentials or OIDC trust configuration;
- staging API base URL for post-deploy checks;
- resource sizing, autoscaling, restart policy, and cost limits.

Prefer GitHub Actions OIDC federation when the chosen provider supports it, with repository/environment/branch claims restricted to the intended deployment workflow. Avoid long-lived cloud credentials where short-lived OIDC credentials are available.

## Deployment safety

1. Pull requests and pushes run CI only.
2. A provider-specific deploy job is not enabled until the provider is selected and explicitly approved.
3. Staging and Production use separate secrets, database roles, and JWT signing keys.
4. The deployment process must not run Alembic against Supabase automatically until the schema audit is complete and migration execution is separately approved.
5. Production deployment, payment activation, supplier purchasing, and shipment execution remain disabled.

## Payment integration

`NOWPAYMENTS_API_KEY` and `NOWPAYMENTS_IPN_SECRET` are not referenced by the current application code or workflows. Checkout remains HTTP 501. Do not add payment-provider credentials until the integration is implemented and independently approved.
