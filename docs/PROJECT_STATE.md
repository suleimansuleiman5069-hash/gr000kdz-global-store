# GR000KdZ Global Marketplace — Project State

Last verified: 2026-12-27 (UTC)

## Source of truth
- Repository: `suleimansuleiman5069-hash/gr000kdz-global-store`
- Production branch: `main`
- Main commit inspected: `10eae37b1c278c530b8aebf4f3acf9d18d730045`
- Supabase project: `ejavyfmrtowqeasvlqca` (PostgreSQL 17.12, eu-central-1)
- Existing Cloudflare Worker: `gr000kdz-global-store.gr00okdz.workers.dev`
- Cloudflare account worker subdomain: `gr00okdz`

## Verified infrastructure
- Supabase project reports ACTIVE_HEALTHY.
- Seventeen public tables were inspected; all seventeen have RLS enabled.
- `gr000kdz_app` exists, has no elevated role attributes, has no role memberships, owns no public tables, has USAGE but not CREATE on public, and has 17 explicit policies.
- `gr000kdz_app` is currently NOLOGIN. Its required table grants exist; immutable ledger/audit tables do not grant UPDATE/DELETE, and supplier_offers is SELECT-only.
- Cloudflare has one deployed Worker, `gr000kdz-global-store`, with a workers.dev subdomain.
- Hyperdrive config `gr000kdz-postgres` exists, but its origin user is currently `postgres`. It is not bound to the existing edge Worker.
- Cloudflare Containers API returned HTTP 401 with an explicit requirement for a Workers Paid plan.
- Existing Worker settings show secret bindings, but secret presence is not proof of webhook, database or application readiness.

## Release and CI status
- Latest main SHA: `10eae37b1c278c530b8aebf4f3acf9d18d730045`.
- Open PRs inspected: #30, #31, #32 and #33.
- CI run `52143362813`, attempt 2, failed before any job step. GitHub reported `runner_id=0`, empty runner name and `steps=[]` for each job. This is runner provisioning failure, not a code-test result.
- PR #31 now includes commits `4f17f13ed9efc12e1f9d385379ca84872263d72e` and `186572b944ce8a54a112aacfb5d7698fbb92ad3c`, which make Python Worker dry-run builds required instead of non-blocking.
- New CI runs for PR #31 were queued at the last check; no successful result is claimed.
- No production deployment of the Python Worker has been verified.

## Commercial safety gates
Payments, checkout, refunds, supplier dispatch, external digital delivery and Telegram webhook activation remain disabled/unverified. No revenue is recognized without confirmed settlement.

## Current release verdict
NOT PRODUCTION READY. Do not merge or deploy while CI is unable to execute steps, the production DB login is not provisioned with least privilege, Hyperdrive is not bound to the candidate runtime, and production readiness checks are not passing.
