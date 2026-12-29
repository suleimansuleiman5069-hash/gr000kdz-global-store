# GR000KdZ Global Marketplace

**Think Global. Lead Forward.**

Official repository: `suleimansuleiman5069-hash/gr000kdz-global-store`  
Production database: Supabase project `GR000KDZ_OFFICIAL` (`eu-central-1`).

**Current version: 0.7.0 (launch foundation; deployment not yet verified)**

## Current implementation status

- PostgreSQL-backed global product catalog with one shared eligibility service and category taxonomy for REST and Telegram.
- Customer-facing products require explicit final-price and destination verification; unverified products remain hidden.
- Verified worldwide and country-scoped product availability, including exclusions; supported categories include Telegram accounts, game cards, connectivity/top-ups, chat services, Binance services, subscriptions, software, digital products, physical goods, and other services.
- Final-price and product-availability changes require administrative authentication, reviewed cost inputs, a cost-review reference, and audit events.
- Product detail and unpaid order creation apply the same destination-country eligibility rule.
- Telegram supports an ephemeral destination-country choice; the selected country is carried in callback navigation and is not stored in the customer profile.
- Pricing enforces minimum gross margin on the final sell price (gross profit divided by sell price), not markup on cost; prices are rounded upward to cents.
- PostgreSQL-backed supplier records and a verified supplier-offer registry, restricted to administrative access. New suppliers remain inactive until explicitly activated against a documented settlement-terms reference; offers remain drafts until independently verified.
- PostgreSQL-backed unpaid order creation with idempotency and audit event.
- Telegram customers can view their latest 10 orders and owner-scoped status timelines; supplier identifiers and internal audit metadata are not exposed.
- Telegram webhook endpoint authenticates updates with `X-Telegram-Bot-Api-Secret-Token`.
- PostgreSQL-backed digital product drafts with quality and rights gates.
- Telegram identity stores only Telegram numeric ID, public username, and system timestamps.
- Digital products require quality, commercial-rights, verified final-price, and verified destination-availability gates before publication. Non-digital supplier offers are now matched through the same product identity and destination scope; taxonomy support alone never makes an offer sellable.
- New unpaid orders pass through CREATED → PRICE_VALIDATED → PAYMENT_PENDING using Order Guardian validation; the resulting PAYMENT_PENDING state and initial transitions are recorded with audit events.
- **Payments (v0.7.0)**: NOWPayments invoices derive amount/currency from the persisted order; duplicate invoice creation is blocked while an ambiguous provider response is reconciled. IPN uses recursively sorted JSON + HMAC-SHA512 and only `finished` with exact order amount/currency confirms payment. Signed `refunded` callbacks must match the exact invoice amount/currency and any previously recorded payment reference. They move the order to `REFUND_PENDING` even if the capture callback was missed, preserve whether capture evidence was locally known, and require a reversing-journal reconciliation; duplicate refund callbacks are idempotent. Partial, failed, expired, and mismatched callbacks cannot falsely confirm payment. Shipping and supplier dispatch remain paused.
- Persistent double-entry ledger with immutable transaction headers, chart-of-accounts registry, and journal lines.
- Ledger posting, idempotency, and audit logging execute in one database transaction.
- PostgreSQL deferred constraint triggers verify every journal against its header at commit.
- Ledger headers and entries are append-only; corrections must use reversing journal entries.
- Fail-closed administrative API authentication.
- CORS restricted to configured origins.
- Database-backed readiness check.
- Referral attribution via Telegram deep links, manual X/Facebook verification, first-purchase qualification, immutable points ledger, reward redemption requests, agent application/review, and VIP levels (200/350/500 qualified referrals, 60-day validity).
- Customer points: $1.50 order discount per point (minimum $5 cash balance), $1 programming credit per point, and $0.90 USDT per point (minimum 30 points). Credit and USDT fulfilment remain admin-reviewed/manual; no automatic payouts.

## Payments API (feature-flagged)

- `GET /payments/status` — reports whether payments are ready.
- `POST /payments/invoice` — creates a NOWPayments invoice from the stored order amount and currency; administrative authentication is required. Telegram checkout uses the same service with Telegram order ownership enforced.
- `POST /payments/ipn` — NOWPayments IPN endpoint. Verifies the recursively sorted JSON payload signature (`x-nowpayments-sig`, HMAC-SHA512), exact order amount/currency, and the stored invoice state before any state change. Checkout is fail-closed: the global `PAYMENTS_ENABLED` switch, an active production provider configured through the private Admin Bot, and the double-entry ledger gate must all pass. Provider credentials are stored in the encrypted database vault, not in deployment environment variables.
- `GET /payments/admin/refunds` — lists signed provider refunds awaiting an accounting reversal, including whether the capture callback was locally observed; requires administrative authentication. It is a reconciliation queue, not a refund execution endpoint.

Activation requires:

```
PAYMENTS_ENABLED=false
# NOWPayments API_KEY and IPN_SECRET are entered only through the private Admin Bot.
```

## Internal digital fulfilment

- Original digital files are packaged under `app/assets/digital/` and sent to the owning Telegram account only after verified settlement.
- SHA-256 content integrity is recorded before delivery. A durable outbox tracks `pending → sending → sent/failed`; ambiguous sends require administrator reconciliation to avoid duplicate delivery.
- Cloudflare scheduled maintenance retries only pending deliveries. External supplier dispatch remains paused.

## Referral and loyalty contract

- Telegram deep link format: `https://t.me/GR000KDZ_GLOBAL_STORE_BOT?start=ref_CODE`. Attribution is immutable after the first assignment; self-referrals are rejected.
- Normal referral qualification: verified X follow + verified Facebook follow + first fully confirmed purchase; reward is 1 point.
- Agent referral qualification: both social checks + approved agent status + first wholesale-eligible purchase; reward is 10 points. Social evidence is currently administrator-reviewed, not OAuth-verified.
- VIP thresholds: VIP1 200, VIP2 350, VIP3 500 qualified referrals; each activation lasts 60 days. VIP discount rates are not hard-coded because no approved percentages exist.
- Points: 1 point = $1.50 order discount while preserving at least $5 cash due; 1 point = $1 programming credit; 1 point = $0.90 USDT with a 30-point minimum. Credit/USDT redemptions are queued for admin review and manual fulfillment.

## Product availability contract

Availability is stored in the product's internal metadata and is never exposed as supplier infrastructure:

- `pricing_verified`: set only from a verified, active supplier offer; the source offer ID and supplier verification reference are mandatory. The backend derives supplier cost, shipping, mandatory fees, and the minimum gross margin from that offer.
- `availability_verified`: must be explicitly `true` with a non-empty `availability_verification_reference` documenting the market-coverage evidence.
- `availability_scope`: `worldwide` or `countries`.
- `available_countries`: required for verified country-scoped products; use an explicit allow-list when country exclusions exist.
- `excluded_countries`: countries excluded from a worldwide or country-scoped offer.
- With no destination country, only verified worldwide products with no exclusions are shown.
- With a destination country, the product must be verified and match the selected scope.
- The same rules apply to catalog listing, product detail, and unpaid order creation. Both verification flags require evidence references; final price additionally requires a verified supplier offer.
- Telegram destination selection is session-navigation data only; it is not persisted as a customer attribute.

Administrative final-price update: `PUT /products/{sku}/price` (requires `X-Admin-Key`, a verified `supplier_offer_id`, and a pricing-review reference; supplier cost, shipping, mandatory fees, and the configured minimum margin are loaded/calculated server-side). Administrative availability update: `PUT /products/{sku}/availability` (requires `X-Admin-Key` and a market-evidence reference). Unified publication: `POST /products/{sku}/publish` (requires `X-Admin-Key` and `publish_confirmed=true`; rechecks live supplier status, offer expiry, price provenance/margin, every advertised destination, and digital quality/rights where applicable). Supplier lifecycle: `POST /suppliers` creates an inactive supplier with a settlement-terms reference; `PUT /suppliers/{supplier_code}/activate` explicitly activates it; `PUT /suppliers/{supplier_code}/deactivate` disables it; `POST /suppliers/offers` creates a draft offer; `PUT /suppliers/offers/{offer_id}/verify` verifies an offer against a reference; `PUT /suppliers/offers/{offer_id}/disable` disables an offer with an audit reason; `GET /suppliers/products/{sku}/offers?destination_country=DZ` previews verified, active, in-date offers ranked by the configured 30/25/20/15/10 supplier weights. Supplier ranking is advisory only; it does not select or submit an offer automatically. Customer catalog: `GET /products/catalog?destination_country=DZ`.

## Runtime configuration

Required for database-backed routes:

- `DATABASE_URL`: PostgreSQL connection string for the backend runtime.

Required to enable administrative writes:

- `ADMIN_API_KEY`: high-entropy secret stored only in the backend secret manager.

Optional bot runtime:

- `TELEGRAM_BOT_TOKEN`: server-side only.

Payments (optional):

- `PAYMENTS_ENABLED` is the global checkout kill switch. NOWPayments credentials and callback configuration are managed through the private Admin Bot and encrypted provider vault.

Set `CORS_ALLOWED_ORIGINS` to exact trusted frontend origins. Do not use wildcard origins in production.

## Local development

```bash
cp .env.example .env
pip install -e ".[dev]"
ruff check app tests migrations
pytest -q
```

## Ledger API

- `POST /accounting/ledger/accounts`: registers an immutable ledger account; requires `X-Admin-Key`.
- `GET /accounting/ledger/accounts`: lists registered accounts; requires `X-Admin-Key`.
- `POST /accounting/ledger/validate`: validates a journal without writing it.
- `POST /accounting/ledger/transactions`: posts a balanced journal atomically; requires `X-Admin-Key` and `Idempotency-Key`.
- `GET /accounting/ledger/transactions/{transaction_id}`: reads a posted journal; requires `X-Admin-Key`.

Accounts must be explicitly registered before posting; no chart-of-accounts defaults are seeded. Account codes, account type, and normal balance are immutable. Amounts are integer minor units. Every line must reference a registered account and contain exactly one positive debit or credit; all lines in a transaction must use one currency. A transaction header stores the hashed idempotency key, request fingerprint, currency, and expected total. A reused idempotency key with different input returns a conflict. Database-level deferred validation and append-only guards are introduced by `migrations/versions/20261226_0002_ledger_posting_guards.py`.

## Safety boundaries

- Real money movement requires a two-person-approved production provider in the Admin Bot, `PAYMENTS_ENABLED=true`, and the tested double-entry posting gate. The global kill switch remains `false` by default; sandbox credentials and tests do not authorize live collection.
- IPN signature is mandatory before any payment-status change.
- Supplier records are not exposed through the public catalog.
- Ledger postings are internal accounting records and do not represent verified settlement or revenue.
- No real revenue is recognized without verified settlement (IPN confirmed).
- Do not put credentials in source files, commits, logs, or client-side code.

See `docs/DEPLOYMENT.md`, `docs/SECURITY.md`, and `docs/SECRETS.md`.
