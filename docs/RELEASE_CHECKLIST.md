# GR000KdZ Global Marketplace — Release Checklist

A release is blocked unless every applicable item is evidenced.

## Source and CI
- [ ] PR reviewed; no direct unreviewed production change.
- [ ] CI jobs have a real runner ID/name and non-empty executed steps.
- [ ] Ruff, unit, integration, dependency and security scans pass.
- [ ] PostgreSQL migrations apply cleanly to an isolated database.
- [ ] Build and Cloudflare dry-run build pass.
- [ ] Required status checks are enforced on main.

## Runtime and database
- [ ] Runtime uses a dedicated `gr000kdz_app` login, never postgres/service_role.
- [ ] Hyperdrive is bound to the intended Worker and least-privilege role.
- [ ] RLS, policies, grants, immutable ledger and audit protections pass verification.
- [ ] `/health` and `/ready` are checked separately; readiness requires real dependencies.
- [ ] Deployment ID and rollback target are recorded.

## Customer and commercial operations
- [ ] Telegram webhook authentication and real update handling tested.
- [ ] Catalog prices and availability have current verification evidence.
- [ ] Payment signatures, amount/currency matching, replay protection and idempotency tested.
- [ ] Ledger capture/refund postings are atomic and balanced.
- [ ] Supplier dispatch and digital delivery are disabled unless separately approved.
- [ ] No real payments/refunds/transfers without explicit authorization.

## Post-deploy
- [ ] Production liveness and readiness verified.
- [ ] Critical API journeys and Telegram flows smoke-tested.
- [ ] Logs, metrics, alerting and recovery path checked.
- [ ] No customer-facing claim exceeds verified capability.
