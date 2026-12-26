# Cloudflare deployment — GR000KdZ Global Store

## Deployment topology

- Cloudflare Worker: gr000kdz-global-store-api-staging — staging-only edge gateway.
- Cloudflare Container: runs the existing Linux Docker image and FastAPI application on port 8000.
- Durable Object: starts the API container on demand and forwards HTTP requests.
- Supabase PostgreSQL: remains the system of record. The API connects through the configured PostgreSQL connection string.
- Telegram: webhook endpoint is supported by the API; the Telegram webhook is not registered or enabled by deployment.

The API is intentionally deployed as a Linux Container rather than a Python Worker. The current application uses asynchronous SQLAlchemy. Cloudflare's Python Workers documentation currently states that only synchronous SQLAlchemy is supported; async SQLAlchemy is not supported in that runtime. Containers preserve the existing tested FastAPI + SQLAlchemy async runtime without a risky ORM rewrite.

## Platform requirements

Cloudflare Containers are available on the Workers Paid plan. The first deploy also requires Docker-compatible image building in the deployment environment.

For least privilege, create an empty Worker named gr000kdz-global-store-api-staging in the Cloudflare dashboard before adding the deployment token. Then create an account API token with the Workers Editor role scoped only to that Worker. This allows Wrangler to update the existing Worker and its Durable Object binding without granting account-wide Worker administration. Creating a brand-new Worker through the API requires Workers Admin at product scope; avoid that broader grant by pre-creating the named Worker. No zone or DNS permissions are required for the workers.dev staging endpoint.

## GitHub environment

Create a protected GitHub environment named cloudflare-staging and add only these deployment secrets:

- CLOUDFLARE_API_TOKEN — account API token with Workers Editor scoped only to the pre-created staging Worker.
- CLOUDFLARE_ACCOUNT_ID — Cloudflare account identifier.

Keep application/runtime secrets in Cloudflare itself, not GitHub. In the Cloudflare dashboard open the pre-created Worker, then Settings → Variables and Secrets, and add these as encrypted secrets:

- STAGING_ACCESS_KEY — random value of at least 32 characters.
- DATABASE_URL — Supabase PostgreSQL connection string in postgresql+asyncpg:// format. Use a database connection/pooler endpoint that is reachable from Cloudflare Containers.
- ADMIN_API_KEY — high-entropy value of at least 32 characters.
- TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET — optional paired secrets; leave unset until Telegram webhook activation is approved.

Do not commit any of these values. Never put a Supabase service-role key in frontend code or a Worker vars block.

## Runtime secrets and deployment

The manual workflow .github/workflows/cloudflare-staging-deploy.yml deploys the Worker and Container using only the scoped Cloudflare API token. It does not read, copy, or expose database, admin, staging, or Telegram runtime secrets. Configure those directly in Cloudflare before deployment.

Run it only after:
1. The Cloudflare Workers Paid plan and Container availability are confirmed.
2. The GitHub environment contains the scoped Cloudflare token and account ID.
3. The Cloudflare Worker runtime secrets above are configured directly in Cloudflare.
4. The Supabase connection string is tested and points to the intended project.

All staging requests require the X-Staging-Key header and return 403 without it; if the key is not configured, the gateway returns 503. The only exception is POST /webhooks/telegram, which is authenticated by the Telegram secret-token header inside FastAPI. The staging gate prevents accidental public exposure while the storefront and production configuration are incomplete.

## Telegram webhook

The FastAPI API exposes POST /webhooks/telegram. It requires both TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET as Cloudflare Worker secrets. The handler validates Telegram's X-Telegram-Bot-Api-Secret-Token header before dispatching updates to aiogram.

The Telegram secrets are configured directly in Cloudflare and are not copied through GitHub Actions. The deployment workflow deliberately does not set Telegram's remote webhook. Register it only after the Telegram administrative connection is approved and the public endpoint is verified. Do not enable long polling inside the API container.

## Readiness and rollout

- GET /health is a liveness check.
- GET /ready verifies database connectivity.
- The edge gateway waits for /ready before forwarding the first request.
- The API container has outbound internet access only because it must reach Supabase and Telegram Bot API when configured.
- Payments, checkout, invoice creation, refunds, and supplier fulfillment remain disabled.

## Production promotion gates

Staging deployment is not a production launch. Production promotion requires:
- all CI, Docker build, dependency, and security checks green;
- staging health, database readiness, webhook authentication, and API regression tests verified;
- production domain, exact CORS origins, Cloudflare Access/WAF/rate-limit policies reviewed;
- Telegram webhook explicitly configured and verified if enabled;
- separate approval for production release and any payment activation.

## Local validation

    npm install
    npx wrangler types
    npx tsc --noEmit
    docker build -t gr000kdz-global-store-api:local .
