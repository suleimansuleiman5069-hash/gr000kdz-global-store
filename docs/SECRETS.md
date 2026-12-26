# Secrets inventory — GR000KdZ Global Store

## Rule

Never commit secret values. Never print secret values in logs, CI output, or reports.

## Application runtime (`.env` / platform env)

| Name | Required for | Notes |
|------|----------------|-------|
| `DATABASE_URL` | API + migrations | Prefer Supabase Postgres connection string with `postgresql+asyncpg://` |
| `TELEGRAM_BOT_TOKEN` | Telegram Bot API | Server-side only; never expose to clients |\n| `TELEGRAM_WEBHOOK_SECRET` | Telegram webhook authentication | 32–256 characters; sent as the Telegram secret-token header |
| `JWT_SIGNING_KEY` | Auth tokens if enabled | Must be long random; not the default |
| `APP_ENV` | Runtime mode | `development` / `production` |
| `MINIMUM_PROFIT_RATE` | Pricing | Non-secret config |
| `LOG_LEVEL` | Logging | Non-secret config |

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

Payment provider secrets must **not** be added until explicit authorization and end-to-end verification. Endpoints remain HTTP 501.

## GitHub Actions

- `CI` does not consume production secrets. The production deploy workflow uses only the secrets required for the selected runtime.
- `Secrets Probe` reports **presence booleans** only for the names above.
- Do not create duplicate aliases for the same secret.

## How to set (operator)

Repository → Settings → Secrets and variables → Actions → New repository secret.
