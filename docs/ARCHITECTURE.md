# GR000KdZ Global Marketplace — Architecture

## Current topology
- GitHub `main`: authoritative source and migration history.
- GitHub Actions: Python tests, PostgreSQL integration tests, security scans, dependency audit and guarded deployment workflow.
- Cloudflare Worker `gr000kdz-global-store`: existing edge shell; not verified as the complete application backend.
- Supabase PostgreSQL: production data store, project `ejavyfmrtowqeasvlqca`.
- Hyperdrive `gr000kdz-postgres`: configured to the Supabase PostgreSQL origin; currently uses the postgres origin account and is not bound to the existing edge Worker.
- FastAPI application: implemented in repository source; production runtime parity is not verified.
- Telegram, supplier, payment, order and loyalty modules exist in source, but source presence does not prove production integration.

## Runtime candidate
PR #31 introduces an isolated Cloudflare Python Worker using FastAPI's ASGI adapter, Python Workers and asyncpg/Hyperdrive. Cloudflare's current documentation supports FastAPI on Python Workers and Hyperdrive connections from Python Workers. The candidate currently exposes liveness, fail-closed readiness, disabled payment status and HTTP 501 for unported routes only. It is a foundation, not feature parity or a production marketplace backend.

## Database security boundary
The application principal must be `gr000kdz_app`, non-superuser, NOINHERIT, non-replication, NOBYPASSRLS, no role memberships, no table ownership and only explicit required grants. Current production role is NOLOGIN. Do not use the postgres owner or Supabase service-role credentials as the application runtime identity.

## Deployment boundary
The existing TypeScript edge Worker must remain untouched until a reviewed integration path exists. Do not use Containers while the account returns a plan-level 401. A Python Worker is a viable non-Container runtime candidate, but must pass tests, Hyperdrive identity checks, route parity review and production health/readiness verification before promotion.
