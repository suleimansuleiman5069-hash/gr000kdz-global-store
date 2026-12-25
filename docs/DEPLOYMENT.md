# Deployment

## Live edge (Cloudflare Workers)

Public URL:

`https://gr000kdz-global-store.gr00okdz.workers.dev`

Verified endpoints:

- `GET /health`
- `GET /ready`
- `GET /catalog`
- `POST /pricing/calculate`
- `POST /payments/checkout` → **501** (payments not authorized)
- `POST /shipping/shipments` → **501**

Script name: `gr000kdz-global-store`  
Account workers.dev subdomain: `gr00okdz`

## Full FastAPI backend

Repository source of truth remains FastAPI + Supabase. Edge worker is the first public surface until a container host runs the full Python API.

Required secrets for full API process:

- `DATABASE_URL` (Supabase async)
- `TELEGRAM_BOT_TOKEN` (bot process only)
- `JWT_SIGNING_KEY`

## Target stack

- Edge API: Cloudflare Workers (deployed)
- DB: Supabase Postgres `ejavyfmrtowqeasvlqca`
- Commerce: Telegram + Shoprocket (not live for real charges)
- Payments: disabled until explicit authorization
