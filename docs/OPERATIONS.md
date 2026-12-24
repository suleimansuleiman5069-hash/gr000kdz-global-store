# Operations and production-readiness runbook

## Release posture

This repository remains a pre-production foundation. Payment checkout and shipment
creation return HTTP 501. Product catalog reads use PostgreSQL; product, supplier, coverage, country, user and order writes remain fail-closed (HTTP 501) until durable business workflows are implemented. Do not expose the API publicly or accept customer funds.

## Integrated repository tooling

| Tool | Integration | Verified behavior / limitation |
|---|---|---|
| GitHub Actions | `.github/workflows/ci.yml` | Lint, pytest coverage, PostgreSQL migration, dependency audit, Bandit, Docker build and health smoke test |
| Dependabot | `.github/dependabot.yml` | Weekly Python and Actions update PRs |
| CodeQL | `.github/workflows/codeql.yml` | Local analysis with SARIF artifact; upload to GitHub Security is unavailable until repository Code Scanning is enabled |
| Gitleaks | `.github/workflows/security.yml` | Full-history secret scan on push and PR |
| Ruff | CI | Python lint |
| pytest + pytest-cov | CI | Automated tests and coverage report |
| pip-audit | CI | Audit of resolved third-party Python dependencies; editable local project is excluded |
| Bandit | CI | Python security lint |
| Docker | CI | Image build and HTTP health smoke test |
| Trivy | CI | CRITICAL/HIGH OS and library vulnerability scan of the built image |
| PostgreSQL 16 | CI service | Applies Alembic migrations against an ephemeral database |

Dependency Review was removed because GitHub returned that it is unsupported for this
private repository without the required GitHub security entitlement. pip-audit is the
current dependency vulnerability gate. No claim is made that GitHub-native Secret
Scanning, Code Scanning, CodeRabbit, SonarQube, Snyk, Codecov or Sentry is enabled.
Third-party integrations need compatible account access and, where relevant, secrets.
No paid service is authorized by this repository configuration.

## Environment and secret handling

Use GitHub Environments or a dedicated secret manager. Never commit `.env` files,
bot tokens, JWT keys, provider API keys, database passwords or webhook signing secrets.
Use separate credentials and databases for staging and production.

Required application configuration:
- `DATABASE_URL`: PostgreSQL async SQLAlchemy URL.
- `JWT_SIGNING_KEY`: unique random secret, at least 32 characters in staging/production.
- `JWT_ISSUER` and `JWT_AUDIENCE`: must match the trusted identity provider's signed tokens.
- `TELEGRAM_BOT_TOKEN`: only after the official bot account is confirmed and bot testing is authorized.
- Payment and supplier credentials: only sandbox/test credentials until owner approval.

The development JWT fallback and placeholder database password are rejected by settings
validation when `APP_ENV` is `staging` or `production`.

## Known implementation gaps

1. HS256 JWT verification now checks expiry, issuer, audience, subject and role claims.
   Product, supplier, coverage and country writes require operator/admin roles before returning HTTP 501; supplier-directory reads require privileged roles; order creation requires a customer role before returning HTTP 501; user provisioning verifies subject ownership before returning HTTP 501. Full identity-provider integration, token issuance/rotation, tenant/resource authorization, account lifecycle and complete RBAC coverage are still not implemented.
2. The product catalog has read-only PostgreSQL-backed endpoints. Supplier, coverage, country, user and order repositories and transactional service workflows are not implemented; all writes fail closed.
3. The migration now installs PostgreSQL balance, immutability and row-level-security guards for ledger tables. The HTTP ledger endpoint remains validation-only; durable posting services, account authorization, reconciliation and operational reversal workflows are not complete.
4. Pricing now includes supplier, shipping, other fees, payment fee, FX-risk reserve,
   refund-risk reserve and platform cost in the profit-floor calculation. Inputs must
   already be normalized to USD. There is no live FX source, fee discovery, or verified
   supplier/payment cost adapter yet; unknown costs must not be treated as zero.
5. NOWPayments, Smart Glocal, card processing, signed webhooks, refunds and supplier
   fulfillment are not active. Checkout and shipment endpoints remain disabled.
6. The Telegram bot only has a basic /start response and is not connected to live orders.
7. Staging/production hosting, domain, managed database, backup target, monitoring
   endpoint and deployment credentials are not configured.

## Release gates

- Integrate a trusted token issuer and key rotation; complete RBAC and resource/tenant checks.
- Persist business entities and order transitions in PostgreSQL; test migrations and rollback.
- Verify five supplier contracts and API adapters; TOP FLEXY remains non-exclusive.
- Fail closed when supplier, shipping, payment, FX, refund or platform costs are unknown.
- Implement immutable double-entry posting, idempotency, audit trail and reconciliation.
- Verify payment signatures, event replay protection, refunds and delivery in sandbox.
- Connect the bot to authenticated application services.
- Deploy staging with backups, readiness probes, monitoring and a tested rollback.
- Obtain explicit owner approval before production or real-money activity.

## Deployment and recovery

A CI image build is not a deployment. No staging/production host or deployment secrets
are currently configured. After a staging target is supplied, deploy immutable image
digests, run migrations as a controlled release step, verify readiness, and retain the
previous image digest. Roll back application code only when schema compatibility is
confirmed; use forward-fix or restore for irreversible schema changes.

## Incident response

- Disable checkout and webhook processing first if financial integrity is uncertain.
- Preserve provider events, request IDs and immutable audit records.
- Never edit or delete posted ledger entries; use compensating entries.
- Restore database backups only after validating backup integrity and recovery point.
