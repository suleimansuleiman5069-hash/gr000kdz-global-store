# Admin Bot Operations

The Admin Bot shares the production database and the same domain services as the Store Bot. It is invitation-only, requires an authenticated administrator session, and enforces the seeded permission codes.

## Access

- `/start` — identify the administrator account state.
- `/login` — authenticate.
- `/verify-mfa CODE` — complete MFA.
- `/panel` — open permission-filtered control center.
- `/admin-help` — show only the command groups available to the current administrator.
- `/logout` — revoke the current administrator sessions.

## Catalog

- `/products [draft|review|published|archived]`
- `/product-create SKU TYPE PRICE_MINOR TITLE`
- `/product-update SKU title|description|price_minor|type|status VALUE`
- `/product-publish SKU`
- `/product-archive SKU`

New products are created as drafts. Publishing calls the canonical product publication validator; verified price, evidence-backed destination availability, fulfillment eligibility, and a current supplier offer or cleared internal digital asset are required. Archive is a soft-delete; historical orders remain intact.

## Payment provider setup (NOWPayments)

Provider setup is performed in the private Admin Bot chat. The provider secret vault must be configured on the production Worker before accepting credentials.

### Sandbox first

1. Register the sandbox provider:
   `/provider-add nowpayments payment nowpayments sandbox`
2. Store the API key:
   `/provider-secret nowpayments sandbox API_KEY <NOWPAYMENTS_SANDBOX_API_KEY>`
3. Store the IPN secret:
   `/provider-secret nowpayments sandbox IPN_SECRET <NOWPAYMENTS_SANDBOX_IPN_SECRET>`
4. Verify connectivity and create a sandbox-only test invoice:
   `/provider-test nowpayments sandbox`

Secret-bearing commands (`/bootstrap`, `/accept`, `/verify-mfa`, `/login`, and `/provider-secret`) are accepted only in a private chat and fail closed if Telegram cannot delete the incoming message. The `/provider-secret` command encrypts the value with the Provider Secret Vault and never echoes it. Do not send credentials to a group or to the Store Bot.

### Production provider

After sandbox verification, register the production provider separately:

- `/provider-add nowpayments payment nowpayments production`
- `/provider-secret nowpayments production API_KEY <NOWPAYMENTS_API_KEY>`
- `/provider-secret nowpayments production IPN_SECRET <NOWPAYMENTS_IPN_SECRET>`
- `/provider-test nowpayments production`

The production connection test is read-only (status and currencies); it does not create an invoice or move funds. Request provider activation with `/provider-activate nowpayments production`. Two independent administrator approvals are required before execution. Provider activation alone does not override the platform payment kill switch or the ledger readiness gate.

Use `/providers` to inspect key presence, connection-test result, provider readiness, activation state, payment-engine state, and live-collection authorization separately. The command shows only presence/status metadata, never credential values. Use `/provider-history nowpayments production` to inspect non-secret configuration history.

### Refund handling

Verified provider refund notifications are validated against the IPN signature and reconciled with the double-entry ledger. A refund is not marked complete unless the reversing journal is posted. The current NOWPayments integration does not expose a verified automated merchant refund request adapter; provider-side refund requests remain subject to NOWPayments' merchant support process. Do not manually mark an order refunded.

## Suppliers and offers

- `/suppliers`
- `/supplier-create CODE NAME SETTLEMENT_TERMS_REFERENCE`
- `/supplier-activate CODE`
- `/supplier-deactivate CODE REASON`
- `/supplier-offers [SUPPLIER_CODE]`
- `/supplier-offer-create SUPPLIER_CODE PRODUCT_SKU OFFER_CODE COST_MINOR`
- `/supplier-offer-verify OFFER_UUID EVIDENCE_REFERENCE`
- `/supplier-offer-disable OFFER_UUID REASON`

Supplier offer records can be managed by the dedicated application role with SELECT/INSERT/UPDATE only; DELETE remains prohibited. An offer marked verified is not, by itself, proof that a live API adapter is connected. Supplier dispatch remains disabled until a provider-specific API contract, credentials, test evidence, and explicit activation are available.

## Orders and Order Guardian

- `/orders [STATUS]`
- `/order ORDER_UUID`
- `/order-review ORDER_UUID NOTE`
- `/order-fail ORDER_UUID REASON`

The Admin Bot does not permit manual payment confirmation, refund completion, supplier submission, or delivery completion. These transitions require trusted provider/fulfillment evidence through the Order Guardian state machine. `/order-fail` is restricted to unpaid orders before fulfillment.

## Customers, agents, and rewards

- `/customers [TELEGRAM_ID_OR_USERNAME]`
- `/customer TELEGRAM_ID`
- `/customer-suspend TELEGRAM_ID REASON`
- `/customer-unsuspend TELEGRAM_ID REVIEW_REASON`
- `/agents`
- `/agent-review TELEGRAM_ID approve|reject`
- `/redemptions`
- `/redemption-review REDEMPTION_UUID approve|reject`

Customer suspension is reversible and audited. Suspended accounts cannot create new orders, submit agent applications, or request reward redemptions; support remains available. VIP level and loyalty points are derived from qualified activity and the immutable loyalty ledger; the Admin Bot does not offer manual point or VIP overrides.

## Reporting and notifications

- `/reports` — operational totals and lifecycle breakdowns.
- `/finance-report` — double-entry ledger debit/credit totals.
- `/notifications [pending|sent|failed|unknown]`
- `/notification NOTIFICATION_UUID`

Unknown Telegram delivery outcomes are not automatically retried because Telegram may have accepted the message before the connection failed.

## Support

- `/support-queue`
- `/support-ticket TICKET_UUID`
- `/support-reply TICKET_UUID MESSAGE`
- `/support-close TICKET_UUID`
- `/support-assign TICKET_UUID ADMIN_TELEGRAM_ID`
- `/support-priority TICKET_UUID low|normal|high|urgent`

Store Bot customers use `/support`, `/support-ticket`, and `/support-reply`. Both bots persist to the same support tables. Admin replies create an idempotent notification delivery record; unknown outcomes are never resent automatically.

## External integration boundary

Real supplier adapters require vendor-issued API documentation, account approval, endpoint/authentication details, and sandbox credentials. Public information is insufficient to safely implement or claim live TopFlexy, YouToGame, or Mucheng API connectivity. Payments, refunds, supplier dispatch, digital delivery, and public-channel publishing remain independently gated.
