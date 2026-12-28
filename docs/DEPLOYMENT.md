# Deployment

## Existing Cloudflare edge

Public Worker URL:

`https://gr000kdz-global-store.gr00okdz.workers.dev`

The existing Worker is a separately deployed edge surface. This repository branch does not update it. Cloudflare administrative deployment is deferred by the owner.

## FastAPI backend

The source of truth is FastAPI + SQLAlchemy 2 + asyncpg + PostgreSQL.

Required runtime configuration:

- `DATABASE_URL`: PostgreSQL connection string.
- `ADMIN_API_KEY`: backend-only secret required for administrative write routes.
- `CORS_ALLOWED_ORIGINS`: comma-separated exact origins.

Optional bot process:

- `TELEGRAM_BOT_TOKEN`: server-side only.

## Current operational boundaries

- `GET /health` checks process liveness.
- `GET /ready` checks PostgreSQL connectivity and returns 503 when unavailable.
- `GET /products/catalog` reads published products from PostgreSQL.
- `POST /orders` creates an unpaid, idempotent order and requires administrative authentication.
- Supplier and digital-product administration require `X-Admin-Key`.
- Payments, invoice creation, refunds, shipping, and supplier fulfillment remain disabled.

## Production rollout gates

1. CI and tests pass on the release commit.
2. A production PostgreSQL connection is configured in the backend secret manager.
3. `ADMIN_API_KEY` is provisioned outside source control.
4. CORS is set to the exact production frontend origin.
5. Database connectivity and readiness are verified from the deployed runtime.
6. Telegram and Cloudflare administrative connections are enabled by the owner before their deployment steps.
7. Payment-provider selection and activation remain a separate owner decision.

Never treat a GitHub commit or a successful container build as proof of production deployment.

## Isolated Python Worker (non-production)

The experimental Python Worker is an isolated development foundation only:

- Worker name: `gr000kdz-global-store-python-api`
- Source: `cloudflare/python_worker/`
- It does not replace the existing `gr000kdz-global-store` Worker or the current FastAPI/Container API.
- Current implemented endpoints are limited to liveness, readiness and disabled-payment status. Unported application routes return HTTP 501.
- Hyperdrive and a dedicated database login have not been provisioned for this Worker. It must not be deployed to production.
- Payments, Telegram webhook, supplier dispatch and digital delivery remain disabled.

Do not promote this Worker to the production release workflow until application feature parity, isolated database integration, security review, and end-to-end tests have been completed and verified.
