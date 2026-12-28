# GR000KdZ Admin Control Center

## Scope
The Admin Bot is a first-party component of the GR000KdZ Global Store repository. It shares the marketplace backend and database and is delivered through a dedicated Telegram bot identity.

## Architecture decisions
- Telegram is the administrative interface; no separate web dashboard is required in the initial release.
- Authentication is bound to the numeric Telegram user ID, an individual Argon2id password, and MFA. Telegram usernames are display metadata only.
- Base roles are Super Admin, Operations Admin, and Finance Admin. A separately delegated Critical Approver capability supports independent approval without granting platform-owner privileges.
- Authorization combines RBAC with explicit per-user allow/deny overrides. Deny overrides take precedence.
- Administrator access is invitation-only. No public self-registration is permitted.
- Sensitive actions use two distinct approvers. A requester cannot approve their own request, and one administrator can cast at most one vote per request.
- Administrative sessions are short-lived, revocable, and stored only as token hashes.
- Audit records are append-only at the database layer. Secrets, password material, MFA codes, and provider credentials must never be written to audit metadata.
- Admin Bot failure must not stop Store Bot or marketplace order processing.

## Domains exposed by the Admin Bot
Dashboard and health; customers; products and catalog; suppliers and adapter registry; orders and Order Guardian; payment providers and refunds; pricing and profit; campaigns and promo codes; referrals, rewards and VIP; finance and ledger; notifications; system configuration; security; team access; approvals; audit and reports.

## Provider configuration lifecycle
A provider is registered only against a compatible, reviewed adapter. Credentials are stored in a secret vault, not in application tables or Git. Configuration changes are schema-validated and versioned. Sandbox connectivity, authentication, invoice or supplier request, webhook signature, idempotency, reconciliation, and failure-path checks must pass before production activation. Production activation is a separately authorized action and remains fail-closed until all relevant gates pass.

## Operational states
Each integration reports not_configured, configured, sandbox_testing, sandbox_verified, production_pending_approval, production_active, degraded, or disabled. A successful connection test alone never implies production readiness.

## Database foundation
The admin tables persist roles, permissions, per-user overrides, invitations, sessions, approval requests and votes, and append-only audit records. The initial migration seeds role and permission definitions only; it deliberately does not create a privileged user. The first Super Admin must be provisioned through a separately verified bootstrap procedure using an explicitly supplied Telegram numeric ID and secret material.
