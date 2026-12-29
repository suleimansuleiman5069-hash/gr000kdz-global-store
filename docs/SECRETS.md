# Secrets inventory — GR000KdZ Global Store

## Rule

Never commit secret values. Never print secret values in logs, CI output, or reports.

## Application runtime (`.env` / platform env)

| Name | Required for | Notes |
|------|----------------|-------|
| `DATABASE_URL` | Cloudflare Worker runtime | Least-privilege `gr000kdz_app` connection only; stored as a Cloudflare Worker secret, never logged or committed. |
| `TELEGRAM_BOT_TOKEN` | Telegram Bot API | Server-side only; never expose to clients |
| `TELEGRAM_WEBHOOK_SECRET` | Telegram webhook authentication | 32–256 characters; sent as the Telegram secret-token header |
| `ADMIN_TELEGRAM_BOT_TOKEN` | Dedicated admin Telegram bot | Separate bot token; never reuse the customer bot token |
| `ADMIN_TELEGRAM_MODE` | Admin bot transport | `webhook` (default) uses the API webhook; `polling` enables the optional `admin-bot` Compose profile. Use exactly one mode per bot token. |
| `ADMIN_TELEGRAM_WEBHOOK_SECRET` | Admin Telegram webhook authentication | Required in webhook mode; 32–256 characters |
| `ADMIN_MFA_ENCRYPTION_KEY` | Admin MFA secret encryption | Fernet key; keep in secret manager only |
| `ADMIN_BOOTSTRAP_TOKEN` | Initial Super Admin bootstrap | One-time secret; rotate/remove after bootstrap |
| `PROVIDER_SECRET_ENCRYPTION_KEY` | Provider credential vault | Fernet key stored only as a Cloudflare Worker secret; never place in GitHub, `.env`, or logs |
| `JWT_SIGNING_KEY` | Auth tokens if enabled | Must be long random; not the default |
| `APP_ENV` | Runtime mode | `development` / `production` |
| `MINIMUM_PROFIT_RATE` | Pricing | Non-secret config |
| `LOG_LEVEL` | Logging | Non-secret config |

The Admin Bot reuses the existing database-backed administrator identities, MFA, sessions, RBAC/ABAC permissions, approval workflow, and immutable audit log. Do not add a second Telegram-ID allowlist or a second dispatcher. In polling mode, the runner removes the webhook without dropping pending updates; in webhook mode, only the API webhook endpoint consumes updates.

## Supabase-related (if used by API or CI)

| Name | Purpose |
|------|---------|
| `SUPABASE_URL` | Project API URL |
| `SUPABASE_ANON_KEY` | Public client key only |
| `SUPABASE_SERVICE_ROLE_KEY` | Server-side only; never expose to browser/Telegram clients |

## Cloudflare (when deploying)

| Name | Purpose |
|------|---------|
| `CLOUDFLARE_API_TOKEN` | GitHub secret containing the existing Cloudflare Global API Key (legacy secret name retained for compatibility) |
| `CLOUDFLARE_GLOBAL_API_KEY` | Optional preferred GitHub secret name for the Cloudflare Global API Key; takes precedence over the legacy secret above |
| `CLOUDFLARE_EMAIL` | Cloudflare account login email paired with the Global API Key |
| `CLOUDFLARE_ACCOUNT_ID` | Target Cloudflare account ID |

## Payments

Provider API credentials must be entered only through the private Admin Bot. They are Fernet-encrypted in `integration_secrets` and must never be stored in GitHub, `.env`, Cloudflare bindings, or audit logs. Sandbox testing is separate from production activation; production activation requires two independent administrator approvals. Checkout remains disabled unless `PAYMENTS_ENABLED`, an active production provider, and the tested double-entry ledger gate all pass. The ledger posting gate is implemented and covered by PostgreSQL integration tests; the global payment kill switch remains `false` by default.

## GitHub Actions

- `CI` does not consume production secrets. The production deploy workflow uses only the secrets required for the selected runtime.
- `Secrets Probe` reports **presence booleans** only for the names above.
- Do not create duplicate aliases for the same secret.

## How to set (operator)

Repository → Settings → Secrets and variables → Actions → New repository secret. For Global API Key authentication, configure `CLOUDFLARE_EMAIL` with the account login email. The workflow maps the existing legacy `CLOUDFLARE_API_TOKEN` secret to Wrangler's `CLOUDFLARE_API_KEY` variable and uses `X-Auth-Key` / `X-Auth-Email` for direct Cloudflare API requests. Do not configure both Global API Key and API Token authentication under the same workflow run.

## Cloudflare production deployment

| Name | Type | Purpose |
|------|------|---------|
| `CLOUDFLARE_API_TOKEN` or `CLOUDFLARE_GLOBAL_API_KEY` | GitHub secret | Cloudflare Global API Key. The legacy `CLOUDFLARE_API_TOKEN` name remains supported; the preferred name is `CLOUDFLARE_GLOBAL_API_KEY`. |
| `CLOUDFLARE_EMAIL` | GitHub secret | Cloudflare account login email required with the Global API Key. |
| `CLOUDFLARE_ACCOUNT_ID` | GitHub secret | Target Cloudflare account ID |
| `DATABASE_ADMIN_URL` | GitHub secret (one-time bootstrap; `DATABASE_URL` is accepted as a temporary fallback) | Trusted PostgreSQL owner/CREATEROLE connection used only to provision the least-privilege app login. Never forwarded to the Worker. |

| `ADMIN_API_KEY` | Cloudflare Worker secret | Internal admin API and scheduled maintenance authentication; deployment verifies its binding exists without reading its value. |
| `PRODUCTION_API_BASE_URL` | GitHub repository/environment variable (optional) | Override the default production URL `https://gr000kdz-global-store.gr00okdz.workers.dev` |
| `CORS_ALLOWED_ORIGINS` | GitHub environment variable (optional) | Exact trusted browser origins; leave empty for Telegram-only API |
| `PAYMENTS_ENABLED` | GitHub environment variable | Defaults to `false`; remains false until provider approval and all payment controls are ready |
| `TELEGRAM_WEBHOOK_ENABLED` | GitHub environment variable | Enables the official customer Store Bot webhook; deployment verifies the registered URL and bot identity. |
| `ADMIN_TELEGRAM_WEBHOOK_ENABLED` | GitHub environment variable | Enables the dedicated Admin Bot webhook; the first Super Admin must still complete the one-time bootstrap and MFA enrollment. |
| `DIGITAL_DELIVERY_ENABLED` | GitHub environment variable | Enables delivery of approved internal digital assets only. |
| `SUPPLIER_DISPATCH_ENABLED` | GitHub environment variable | Must remain `false` until a provider-specific adapter, active offer, settlement terms, and supplier test are verified. |
| `SCHEDULED_MAINTENANCE_ENABLED` | GitHub environment variable | Enables the Worker cron-driven retry and maintenance path. |

`DATABASE_ADMIN_URL` must use the Supabase Session Pooler connection copied from Dashboard → Connect, not the Direct connection, when GitHub Actions cannot resolve the IPv6-only `db.*.supabase.co` host; the pooler username must be `postgres.<project-ref>` (the workflow normalizes `postgres` automatically).


The production workflow deploys the bot/API with checkout disabled by default. On first deployment it provisions a random `gr000kdz_app` login from `DATABASE_ADMIN_URL`, verifies the role restrictions and 42 RLS policies, and writes the resulting `DATABASE_URL` directly to Cloudflare without printing it. The admin connection is never forwarded to the Worker. `ADMIN_API_KEY` remains a Cloudflare runtime secret. NOWPayments API and IPN credentials are entered through the private Admin Bot, encrypted in the database vault, and read by the payment adapter only from an active provider record; the deployment workflow never copies provider credentials into Worker bindings. The HTTPS IPN callback is derived and pinned by the provider configuration. The double-entry capture/refund posting gate is covered by PostgreSQL integration tests; live checkout remains unavailable because `PAYMENTS_ENABLED` stays `false` and no production provider is active yet. `DIGITAL_DELIVERY_ENABLED` controls the verified internal digital-asset delivery path; `SUPPLIER_DISPATCH_ENABLED` must remain false until a provider-specific adapter and live supplier test are approved.

## Required database runtime role

Do not use the Supabase `postgres` owner connection as the production API `DATABASE_URL`. The API readiness gate rejects a database role that can update/delete audit or ledger rows, or delete orders/products/assets/delivery records.

1. Provision `gr000kdz_app` separately through a trusted PostgreSQL session using a unique password generated in a secret manager. The hardening script deliberately refuses to create a login or set a password.
2. For interactive `psql`, securely prompt for the password and create the login:

   ```sql
   \\prompt -s app_role_password 'New application role password: '
   CREATE ROLE gr000kdz_app LOGIN PASSWORD :'app_role_password'
     NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
   \\unset app_role_password
   ```

   If the role already exists, rotate its password through the trusted PostgreSQL session. Never commit or share the password.
3. Run `supabase/manual/create_gr000kdz_app_role.sql` in the Supabase SQL editor to apply RLS policies and least-privilege grants. The script fails closed if the login has not been provisioned.
4. Verify the script output: `bypass_rls=false`, `policy_count=42`, and all privilege flags false.
5. Set the GitHub production environment secret `DATABASE_URL` to the async PostgreSQL connection string for `gr000kdz_app` (not `postgres`).
6. The app role has explicit SELECT/INSERT/UPDATE grants only where required; audit events and ledgers are append-only. It cannot run migrations; schema changes remain an administrative operation.


## Official Telegram channel
- `TELEGRAM_CHANNEL_USERNAME` — public channel destination, e.g. `@channel_name`; required only when `CHANNEL_PUBLISHING_ENABLED=true`.
- `CHANNEL_PUBLISHING_ENABLED` — GitHub production environment variable, defaults to `false`. It is an explicit activation gate, not a secret.
- AI and payment provider API keys are not GitHub environment secrets. They are entered through the private Admin Bot and encrypted in the provider vault. `PROVIDER_SECRET_ENCRYPTION_KEY` is a separately generated Fernet key stored only as a Cloudflare Worker secret; the deploy workflow verifies its presence without reading or overwriting its value. The Admin Bot displays credential presence and readiness metadata without exposing values.

 
## Support and notification operations
- Customer support tickets and notification delivery history use the existing `DATABASE_URL` application role. No additional secret is required.
- Customer notification delivery uses the Store Bot token (`TELEGRAM_BOT_TOKEN`); no additional Telegram bot token is introduced.
- Notification outcomes are stored as `sent`, `failed`, or `unknown`. Unknown outcomes are not retried automatically to avoid duplicate messages.
