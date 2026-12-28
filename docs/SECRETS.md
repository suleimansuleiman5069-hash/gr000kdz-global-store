# Secrets inventory — GR000KdZ Global Store

## Rule

Never commit secret values. Never print secret values in logs, CI output, or reports.

## Application runtime (`.env` / platform env)

| Name | Required for | Notes |
|------|----------------|-------|
| `DATABASE_URL` | API + migrations | Use `postgresql+asyncpg://` for production. Percent-encode reserved characters in username/password (for example `@` as `%40`, `/` as `%2F`, and `#` as `%23`). Never log or commit the URL. |
| `TELEGRAM_BOT_TOKEN` | Telegram Bot API | Server-side only; never expose to clients |
| `TELEGRAM_WEBHOOK_SECRET` | Telegram webhook authentication | 32–256 characters; sent as the Telegram secret-token header |
| `ADMIN_TELEGRAM_BOT_TOKEN` | Dedicated admin Telegram bot | Separate bot token; never reuse the customer bot token |
| `ADMIN_TELEGRAM_MODE` | Admin bot transport | `webhook` (default) uses the API webhook; `polling` enables the optional `admin-bot` Compose profile. Use exactly one mode per bot token. |
| `ADMIN_TELEGRAM_WEBHOOK_SECRET` | Admin Telegram webhook authentication | Required in webhook mode; 32–256 characters |
| `ADMIN_MFA_ENCRYPTION_KEY` | Admin MFA secret encryption | Fernet key; keep in secret manager only |
| `ADMIN_BOOTSTRAP_TOKEN` | Initial Super Admin bootstrap | One-time secret; rotate/remove after bootstrap |
| `PROVIDER_SECRET_ENCRYPTION_KEY` | Provider credential vault | Fernet key; keep in secret manager only |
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
| `CLOUDFLARE_API_TOKEN` | Deploy / DNS automation |
| `CLOUDFLARE_ACCOUNT_ID` | Account scope |

## Payments

Payment provider secrets must **not** be added until explicit authorization and end-to-end verification. Checkout remains disabled unless `PAYMENTS_ENABLED` and a code-controlled double-entry posting gate are both satisfied. The code gate is hard-coded false until capture, delivery revenue recognition, provider refunds and reversing journals are integrated and tested. Provider secrets alone cannot activate checkout.

## GitHub Actions

- `CI` does not consume production secrets. The production deploy workflow uses only the secrets required for the selected runtime.
- `Secrets Probe` reports **presence booleans** only for the names above.
- Do not create duplicate aliases for the same secret.

## How to set (operator)

Repository → Settings → Secrets and variables → Actions → New repository secret.

## Cloudflare production deployment

| Name | Type | Purpose |
|------|------|---------|
| `CLOUDFLARE_API_TOKEN` | GitHub secret | Deploy Worker and Container, manage Durable Object binding |
| `CLOUDFLARE_ACCOUNT_ID` | GitHub secret | Target Cloudflare account |
| `DATABASE_URL` | GitHub secret | PostgreSQL async connection string |
| `ADMIN_API_KEY` | GitHub secret | Internal admin API and scheduled maintenance authentication |
| `PRODUCTION_API_BASE_URL` | GitHub environment variable (optional) | Override the workers.dev URL discovered from the deployment output |
| `CORS_ALLOWED_ORIGINS` | GitHub environment variable (optional) | Exact trusted browser origins; leave empty for Telegram-only API |
| `PAYMENTS_ENABLED` | GitHub environment variable | Defaults to `false`; remains false until provider approval and all payment controls are ready |

The production workflow deploys the bot/API with checkout disabled by default. It requires `NOWPAYMENTS_API_KEY` and `NOWPAYMENTS_IPN_SECRET` only if `PAYMENTS_ENABLED=true`, configures the HTTPS IPN callback, and verifies the payment-status endpoint. Because the code-controlled ledger gate remains false, checkout remains unavailable and the release gate fails if someone tries to enable payments prematurely.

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
- AI provider API keys are not GitHub environment secrets. They are entered through the private Admin Bot, encrypted in the provider vault, and require `PROVIDER_SECRET_ENCRYPTION_KEY` at runtime.

 
## Support and notification operations
- Customer support tickets and notification delivery history use the existing `DATABASE_URL` application role. No additional secret is required.
- Customer notification delivery uses the Store Bot token (`TELEGRAM_BOT_TOKEN`); no additional Telegram bot token is introduced.
- Notification outcomes are stored as `sent`, `failed`, or `unknown`. Unknown outcomes are not retried automatically to avoid duplicate messages.
