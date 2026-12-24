# Staging deployment (Render)

This repository uses Render as the proposed always-on Staging host. The Blueprint is deliberately isolated from Production and provisions one API service, one Telegram polling worker, and one managed PostgreSQL database in Frankfurt.

## Provision the Blueprint

1. Sign in to Render using the business owner's authorized account.
2. Open **New > Blueprint**, connect this repository, and select the existing branch `codex/production-readiness-foundation`.
3. Review the resources before applying: `gr000kdz-staging-api`, `gr000kdz-staging-bot`, and `gr000kdz-staging-db`.
4. The database and both services use paid always-on plans. Do not approve provisioning until the account owner has reviewed the live estimate and authorized the billing.
5. During initial Blueprint setup, enter the existing Telegram bot token into the `TELEGRAM_BOT_TOKEN` prompt for the worker only. Never commit it or paste it into issues, PRs, or chat.
6. Render generates the API and worker JWT signing keys independently. The bot does not issue API JWTs; only the API key is used by the API.
7. After provisioning, copy the two service deploy-hook URLs from each service's Settings page. Add them as GitHub Repository Actions secrets:
   - `RENDER_STAGING_API_DEPLOY_HOOK`
   - `RENDER_STAGING_BOT_DEPLOY_HOOK`
8. Add the API's public HTTPS origin as a GitHub Actions repository variable named `STAGING_API_BASE_URL` (origin only, no trailing slash).
9. The repository secret `TELEGRAM_BOT_TOKEN` is checked by CI without printing its value. The Render worker separately needs the same token entered into Render's secret environment setting.

## Deployment behavior

- CI runs lint, tests, migration checks, dependency audit, Bandit, Docker build, Trivy and the container smoke test.
- Only a successful push to `codex/production-readiness-foundation` can enter the Staging deploy job.
- The job validates the Telegram token using Bot API `getMe` without logging the token, calls the two Render deploy hooks, then polls `/health/ready`.
- Render runs `alembic upgrade head` as the API pre-deploy command. The API's readiness endpoint performs a real PostgreSQL `SELECT 1`.
- The Telegram worker validates PostgreSQL connectivity at startup and during `/start`. Its reply reports the database check result.
- This automation does not deploy to Production and does not enable payment or shipment operations.

## Cost and limitations

At the currently published Render rates, the initial baseline is approximately **US$20.30/month** before bandwidth/overages: two always-on 0.5 CPU / 512 MB services (about $7 each), a 256 MB paid Postgres instance (about $6), and 1 GB database storage (about $0.30). Confirm current pricing in the Render dashboard before provisioning. Free services are not selected because they can sleep and free Postgres is temporary; they are unsuitable for the requested continuously running bot and durable Staging data.

This is a small Staging footprint, not a production capacity recommendation. Monitor memory and database connection usage and resize if the service restarts or reaches limits.

## Operational verification

1. Confirm both Render services show a successful live deploy.
2. Request `https://<api-host>/health` and `/health/ready`; the latter must return HTTP 200 with `database: connected`.
3. Open the Telegram bot and send `/start`. The reply must report the database as connected.
4. Confirm the worker logs show polling started and no repeated database, authorization, or Telegram API errors.
5. Confirm the CI run has a successful `deploy-staging` job.

A valid `getMe` response proves the token is valid, not that the worker is polling. Do not label the bot live until the worker deploy is successful and a real Telegram `/start` response has been observed.

## Secrets inventory

| Name | Storage | Purpose |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | GitHub Repository Secret and Render worker secret | Bot API authentication |
| `RENDER_STAGING_API_DEPLOY_HOOK` | GitHub Repository Secret | Trigger API deploy |
| `RENDER_STAGING_BOT_DEPLOY_HOOK` | GitHub Repository Secret | Trigger worker deploy |
| `STAGING_API_BASE_URL` | GitHub Actions repository variable | Public Staging readiness check |
| `DATABASE_URL` | Render-generated database connection string, injected into API and worker | PostgreSQL connection |
| `JWT_SIGNING_KEY` | Render-generated secret per service | API token verification configuration |

Do not add payment provider keys, live merchant credentials, supplier credentials, or production secrets to this Staging setup.
