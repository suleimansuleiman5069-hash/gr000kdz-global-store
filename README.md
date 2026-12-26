# GR000KdZ Global Marketplace

**Think Global. Lead Forward.**

Official repository: `suleimansuleiman5069-hash/gr000kdz-global-store`  
Production database: Supabase project `GR000KDZ_OFFICIAL` (`eu-central-1`).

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
- Telegram customers can view their latest 10 orders; the history is scoped to the authenticated Telegram numeric ID and exposes no supplier data.
- PostgreSQL-backed digital product drafts with quality and rights gates.
- Telegram identity stores only Telegram numeric ID, public username, and system timestamps.
- Digital products require quality, commercial-rights, verified final-price, and verified destination-availability gates before publication. Non-digital supplier offers are now matched through the same product identity and destination scope; taxonomy support alone never makes an offer sellable.
- New unpaid orders pass through CREATED → PRICE_VALIDATED → PAYMENT_PENDING using Order Guardian validation; the resulting PAYMENT_PENDING state and initial transitions are recorded with audit events. Later payment, supplier, processing, completion, and refund transitions are not yet wired to persistent handlers.
- Persistent double-entry ledger with immutable transaction headers, chart-of-accounts registry, and journal lines.
- Ledger posting, idempotency, and audit logging execute in one database transaction.
- PostgreSQL deferred constraint triggers verify every journal against its header at commit.
- Ledger headers and entries are append-only; corrections must use reversing journal entries.
- Fail-closed administrative API authentication.
- CORS restricted to configured origins.
- Database-backed readiness check.
- Payments and shipping intentionally disabled.
- Cloudflare and Telegram administrative deployment remain deferred.

The ledger API records internal accounting journal entries only. It does not capture, transfer, settle, refund, or verify money. The production Supabase SQL migrations are `supabase/migrations/20261226140000_ledger_posting_guards.sql` and `supabase/migrations/20261226150000_ledger_accounts.sql`; they are included in this branch but have not been applied. The Alembic migrations `20261226_0005_core_catalog_entities.py` and `20261226_0006_supplier_offers.py` create the core catalog/order/supplier/asset tables and supplier offer registry for isolated/self-hosted databases and CI. Matching Supabase SQL migrations are included under `supabase/migrations`, including the minimal Telegram identity table; none of these migrations have been applied to the production project.

The existing Cloudflare Worker is a separate deployed edge surface. Changes on this branch do not change that Worker until a separately authorized deployment is performed.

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

Administrative final-price update: `PUT /products/{sku}/price` (requires `X-Admin-Key`, a verified `supplier_offer_id`, and a pricing-review reference; supplier cost, shipping, mandatory fees, and the configured minimum margin are loaded/calculated server-side). Administrative availability update: `PUT /products/{sku}/availability` (requires `X-Admin-Key` and a market-evidence reference). Unified publication: `POST /products/{sku}/publish` (requires `X-Admin-Key` and `publish_confirmed=true`; rechecks live supplier status, offer expiry, price provenance/margin, every advertised destination, and digital quality/rights where applicable). Supplier lifecycle: `POST /suppliers` creates an inactive supplier with a settlement-terms reference; `PUT /suppliers/{supplier_code}/activate` explicitly activates it; `PUT /suppliers/{supplier_code}/deactivate` disables it; `POST /suppliers/offers` creates a draft offer; `PUT /suppliers/offers/{offer_id}/verify` verifies an offer against a reference; `PUT /suppliers/offers/{offer_id}/disable` disables an offer with an audit reason; `GET /suppliers/products/{sku}/offers?destination_country=DZ` previews verified, active, in-date offers ranked by the configured 30/25/20/15/10 supplier weights. Supplier ranking is advisory only; it does not select or submit an offer automatically. Customer catalog: `GET /products/catalog?destination_country=DZ`. No pricing or availability verification activates payment or supplier fulfillment.

## Runtime configuration

Required for database-backed routes:

- `DATABASE_URL`: PostgreSQL connection string for the backend runtime.

Required to enable administrative writes:

- `ADMIN_API_KEY`: high-entropy secret stored only in the backend secret manager.

Optional bot runtime:

- `TELEGRAM_BOT_TOKEN`: server-side only.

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

- Checkout, invoice creation, payment verification, refunds, and fulfillment are disabled.
- Creating an order records an unpaid order only.
- Supplier records are not exposed through the public catalog.
- Ledger postings are internal accounting records and do not represent verified settlement or revenue.
- No real revenue is recognized without verified settlement.
- Do not put credentials in source files, commits, logs, or client-side code.

See `docs/DEPLOYMENT.md`, `docs/SECURITY.md`, and `docs/SECRETS.md`.
