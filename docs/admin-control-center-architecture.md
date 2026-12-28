# GR000KdZ Admin Control Center

## Scope
The Admin Bot is a first-party component of the GR000KdZ Global Store repository. It shares the marketplace backend and database and is delivered through a dedicated Telegram bot identity.

## Architecture decisions
- Telegram is the administrative interface; no separate web dashboard is required in the initial release.
- Authentication is bound to the numeric Telegram user ID, an individual Argon2id password, and MFA. Telegram usernames are display metadata only.
- Base roles are Super Admin, Operations Admin, and Finance Admin. A separately delegated Critical Approver capability supports independent approval without granting platform-owner privileges.
- Authorization combines RBAC, explicit per-user allow/deny overrides, and ABAC scopes for environment, country, resource type, and approval amount. Deny overrides take precedence.
- Administrator access is invitation-only. No public self-registration is permitted.
- Sensitive actions use two distinct approvers. A requester cannot approve their own request, and one administrator can cast at most one vote per request.
- Administrative sessions are short-lived, revocable, and stored only as token hashes.
- Audit records are append-only at the database layer. Telegram webhook update IDs are claimed with a lease to prevent concurrent replay. Secrets, password material, MFA codes, and provider credentials must never be written to audit metadata.
- Admin Bot failure must not stop Store Bot or marketplace order processing.

## Domains exposed by the Admin Bot
Dashboard and health; customers; products and catalog; suppliers and adapter registry; orders and Order Guardian; payment providers and refunds; pricing and profit; campaigns and promo codes; referrals, rewards and VIP; finance and ledger; notifications; system configuration; security; team access; approvals; audit and reports.

## Provider configuration lifecycle
A provider is registered only against a compatible, reviewed adapter. Provider credentials are encrypted with Fernet before storage in the integration_secrets table; the encryption key is held only as a Cloudflare Worker secret and is never stored in Git or the database. Provider configuration has append-only version history and approved rollback that creates a new version; secret values are deliberately excluded from history. Configuration changes are schema-validated. The first implemented adapter is NOWPayments with read-only status/currency connectivity checks and a platform-pinned HTTPS IPN callback. Invoice creation, signed webhook, idempotency, reconciliation, and refund behavior have separate fail-closed gates. Supplier adapters must be implemented and tested against each supplier's verified API contract before registration or production activation. Production activation is a separately authorized action and remains fail-closed until all relevant gates pass.

## Operational states
Each integration reports not_configured, configured, sandbox_testing, sandbox_verified, production_pending_approval, production_active, degraded, or disabled. A successful connection test alone never implies production readiness.

## Database foundation
The admin tables persist roles, permissions, per-user overrides, invitations, sessions, approval requests and votes, and append-only audit records. The initial migration seeds role and permission definitions only; it deliberately does not create a privileged user. The first Super Admin must be provisioned through a separately verified bootstrap procedure using an explicitly supplied Telegram numeric ID and secret material.


## Implemented initial domains
- Telegram /panel exposes permission-filtered live summaries for customers, products, suppliers, orders, payments, promo codes, campaigns, referrals, finance, team, approvals, security, audit, configuration, health, support tickets, and notification deliveries. Support read/manage and notification read permissions are separately assigned to Super Admin and Operations Admin.
- Promo codes are created in DRAFT, support fixed or percentage discounts, currency and order minimums, expiry windows, total and per-user limits, and scoped eligibility. Activation is requested through the two-person approval workflow. Redemption reservation and state transitions are idempotent; customer checkout application remains a separate integration task.
- Provider commands support registration, safe configuration, encrypted secret rotation, immutable configuration history, dual-approved configuration rollback, read-only production connection tests, sandbox invoice tests, two-person production activation, and immediate emergency disable. Secret messages are deleted from the private Admin Bot chat before being stored; secret values are never echoed.
- Payment capture posts a balanced journal: debit NOWPayments clearing and credit unfulfilled-order liability. A verified refund before fulfillment posts the exact reversing journal. Digital delivery completion releases the customer liability into sales revenue. Refunds after fulfillment remain in reconciliation/manual review.
- Checkout remains disabled unless the global kill switch, ledger posting gate, and an active production provider are all satisfied. The provider registry does not by itself enable financial operations.

## Current adapter boundary
NOWPayments is the only currently implemented provider adapter. The registry is extensible, but no supplier adapter is marked production-ready until its authentication, catalog, order submission, status, refund, and webhook contracts are implemented and tested. A connection record or credential alone is not evidence of supplier readiness.


## AI provider management
- AI providers use the same encrypted integration-secret vault as payment and supplier credentials. The first supported adapter is OpenAI-compatible chat completion with an explicit host allowlist; arbitrary endpoints and private-network URLs are rejected to prevent SSRF.
- The Admin Bot exposes AI provider status and secure setup instructions. API keys are accepted only in a private admin command that is deleted before storage, encrypted with `PROVIDER_SECRET_ENCRYPTION_KEY`, and never returned to the panel or audit log.
- AI provider connectivity checks are read-only `GET /models` requests. Provider activation remains subject to the existing two-person approval flow.
- Registering or activating an AI provider does not grant permission to generate or publish public content. Channel publishing requires a separate draft, approval, destination allowlist, single-attempt publication record, and explicit operator action.


## Official Telegram channel publishing
- AI generation creates a persistent draft only. It uses an active, two-person-approved AI provider and a factuality prompt that forbids invented prices, stock, delivery promises, guarantees, reviews, or payment claims.
- Draft content is immutable after approval is requested; edits are permitted only while the draft is still in DRAFT and update the content hash.
- Publication approval uses the existing two-distinct-approver workflow. The requester cannot approve their own request. A Super Admin must execute the approval before the draft becomes APPROVED.
- The final publish command is a separate explicit operator action and is gated by `CHANNEL_PUBLISHING_ENABLED`, the exact configured channel username, and the customer Bot token. The Bot must already have channel posting rights.
- A publish attempt transitions to PUBLISHING before the external call. Ambiguous failures become `PUBLISH_UNKNOWN` and are never retried automatically, preventing duplicate public posts. The state transition blocks a second publish attempt; it is not a Telegram API idempotency guarantee. Published Telegram message IDs are retained for audit.

 
## Support and notification operations
- The Store Bot accepts private `/support MESSAGE` requests and creates persistent customer-owned tickets. Customers may append messages only to tickets owned by their Telegram numeric ID.
- Admin Bot queue and ticket commands require an authenticated administrator session and the dedicated `support.read` or `support.manage` permission. Replies are persisted before the Store Bot sends a customer notification; notification delivery is recorded with an idempotency key.
- Telegram API rejections are recorded as failed. Network timeouts and ambiguous transport outcomes are recorded as unknown and are never retried automatically.
- Notification Center exposes delivery status and recent attempts. Support messages are append-only at the database privilege layer; ticket status and assignment metadata remain mutable under the application role.
- These features do not activate checkout, supplier dispatch, refunds, or automatic customer fulfillment.
