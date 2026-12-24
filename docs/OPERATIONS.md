# Operations and production-readiness runbook

## Current release posture

The repository is an infrastructure foundation, not a production commerce service.
Payment checkout and shipment creation intentionally return HTTP 501. User, supplier,
product, coverage and order routes currently include in-memory or request-echo behavior;
they are not persistent business workflows. Do not expose this API publicly or accept
customer funds until the release gates below are satisfied.

## Automated repository controls

- CI: Ruff, pytest with coverage output, pip-audit, Bandit and Docker image build.
- CodeQL: scheduled and push/PR static analysis for Python.
- Gitleaks: repository-history secret scanning in GitHub Actions.
- Dependency Review: pull-request dependency diff checks.
- Dependabot: weekly Python and GitHub Actions update pull requests.

Third-party SaaS integrations (CodeRabbit, SonarCloud, Snyk, Codecov, Sentry) are
not assumed enabled. They require repository/app installation, account entitlement,
or secrets. Do not add paid services without approval. Codecov upload can be enabled
after a compatible repository token/plan is configured.

## Required environment

Use a dedicated secret manager for deployment. Never commit .env files, bot tokens,
JWT keys, provider API keys, database passwords or webhook signing secrets.
Generate separate credentials for staging and production. Set a strong unique
JWT signing key before enabling authentication. The current development fallback
must never be used in a deployed environment.

## Release gates

1. Authentication, server-side RBAC and tenant/resource authorization are implemented
   and tested. Client-supplied roles are never trusted.
2. All business entities and order state transitions persist in PostgreSQL; migrations
   are reviewed and tested against an ephemeral PostgreSQL service.
3. Supplier adapters have contracts, timeouts, retries, circuit breakers and sanitized
   customer-facing identities. The first five suppliers require verified commercial
   terms; TOP FLEXY is non-exclusive.
4. Pricing uses Decimal/minor units and enforces at least USD 2.00 net contribution
   after supplier, shipping, payment, FX and platform costs. Insufficient/unknown fees
   fail closed.
5. Payments are disabled until provider credentials, webhook signature verification,
   idempotency, reconciliation, refunds, ledger posting and end-to-end sandbox tests
   pass. NOWPayments and Smart Glocal must not be treated as production-ready merely
   because an adapter exists.
6. Double-entry ledger writes are transactional and immutable; each transaction
   balances per currency. Reconciliation and audit trails are independently verified.
7. Bot commands call authenticated application services and never expose supplier
   identifiers, secrets, internal errors or unapproved order actions.
8. Staging is deployed from a protected release candidate, with database backups,
   migration rollback/forward-recovery plan, health/readiness probes and alerting.
9. Production requires explicit owner approval after all gates pass.

## Deployment status

No staging or production host, domain, deployment credentials, database service, or
provider secrets are configured in this repository. CI image build is not a deployment.
A deployment target and credentials must be supplied through repository/environment
secrets before a real staging release can be executed.

## Incident and rollback

- Disable checkout/webhook processing first if financial integrity is uncertain.
- Preserve provider events, request IDs and immutable audit records.
- Do not reverse ledger history by editing/deleting entries; post compensating entries.
- Roll back application images only when the schema remains backward-compatible.
- For irreversible schema changes, use a reviewed forward-fix or restore procedure.
