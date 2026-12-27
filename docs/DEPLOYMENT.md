# Deployment

## Cloudflare production Worker

The only production deployment target is the isolated Python Worker:

- Worker: `gr000kdz-global-store-python-api`
- Runtime: Cloudflare Python Workers + FastAPI ASGI
- PostgreSQL connectivity: Hyperdrive binding `HYPERDRIVE` + `asyncpg`
- Worker configuration: `cloudflare/python_worker/wrangler.jsonc`

The existing `gr000kdz-global-store` Worker is a separate edge surface and must not be modified by this release workflow. The legacy TypeScript/Container API configuration is not used for new production releases.

## Release gates

1. Existing repository CI, ledger integration, security hygiene, security scans and the Python Worker tests/build must pass.
2. A dedicated `gr000kdz_app` PostgreSQL login must be provisioned with a new high-entropy credential.
3. A Cloudflare Hyperdrive configuration must be created against the Supabase direct database endpoint using that dedicated login.
4. Its non-secret configuration ID must be added to `cloudflare/python_worker/wrangler.jsonc` as the `HYPERDRIVE` binding.
5. Cloudflare deployment must pass `/health`, `/ready` and `/payments/status` checks after publishing.

The production workflow fails closed if the Hyperdrive binding is missing or database readiness is not satisfied.

## Runtime boundaries

- `GET /health` checks process liveness only.
- `GET /ready` verifies the Hyperdrive connection, dedicated role attributes, required schema, RLS policies, and critical privilege restrictions.
- Unported application routes return HTTP 501.
- Telegram webhook registration and processing remain disabled.
- Payments, invoice creation, refunds, supplier dispatch and digital delivery remain disabled.
- No customer-facing launch is implied by a successful Worker deployment.

Never treat a GitHub commit, a dry-run build, or a successful `/health` response as proof that the marketplace is ready.
