# Deployment

## Target stack

- API: FastAPI container or Cloudflare-compatible edge path (to be selected)
- DB: Supabase Postgres `ejavyfmrtowqeasvlqca`
- CDN/DNS: Cloudflare (account linked; zone/pages not yet created)
- Commerce surface: Telegram bot + Shoprocket (not live) + future web

## Required secrets (do not commit)

- `DATABASE_URL` (Supabase async connection string)
- `TELEGRAM_BOT_TOKEN`
- `JWT_SIGNING_KEY` (strong random)
- Payment provider keys — **only after authorization**

## CI

GitHub Actions runs on push/PR and every 6 hours: ruff, pytest, secret pattern hygiene.

## Status

Public production traffic is **not** enabled until payment verification and hosting deployment complete.
