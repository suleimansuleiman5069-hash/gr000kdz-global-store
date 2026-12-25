# GR000KdZ Global Store

Modular, zero-inventory cross-border store platform (FastAPI + aiogram + PostgreSQL).

## Current status (v0.2.0)

- Infrastructure foundation + expanded domain models (User, Product, Order, Payment)
- Telegram bot with Arabic UX, category/product/country flow (sandbox mode)
- Pricing engine, ledger primitives, supplier matching hooks
- Payments & shipping intentionally gated (501) until secrets + authorization
- CI: lint, tests, dependency review, Trivy fs scan
- Security: production fail-fast for weak JWT/DB credentials, CORS opt-in, docs disabled in prod

**This build does not execute live payments, create supplier debts, purchase inventory, or ship orders.**

## Architecture

- FastAPI modular monolith
- Telegram bot (aiogram 3)
- PostgreSQL + async SQLAlchemy + Alembic
- Docker Compose for local development
- Zero inventory: suppliers own stock and fulfill after customer sale
- Supplier settlement post-sale only
- Minimum-profit pricing engine + double-entry ledger primitives
- Idempotency + audit event tables

## Quick start

```bash
cp .env.example .env
# set TELEGRAM_BOT_TOKEN if running the bot
docker compose up --build
```

- API: http://localhost:8000
- Health: http://localhost:8000/health
- OpenAPI: http://localhost:8000/docs (disabled when APP_ENV=production)

Bot (profile):

```bash
docker compose --profile bot up bot
# or: python -m app.telegram_bot
```

## Local Python

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
pytest -q
ruff check .
ruff format --check .
```

## Migrations

```bash
alembic upgrade head
```

New tables (Users/Products/Orders/Payments) require a follow-up migration before persistence is enabled.

## Security

- Never commit secrets. Use external secrets manager in deployed environments.
- `JWT_SIGNING_KEY` and `DATABASE_URL` are validated at startup in production.
- Payment webhooks must verify signatures before any state change.
- Least-privilege DB roles and separate API identities are required for production.

## Roadmap (next engineering cycles)

1. Alembic migration for domain tables + repository layer
2. Wire order create → pricing → supplier match → payment intent (NOWPayments)
3. Order Guardian (status machine, refunds, dispute window)
4. Real catalog from DB + Telegram inline product cards
5. Monitoring (structured logs, Sentry/error tracking), staging environment
6. Hardening: rate limits, auth for admin routes, secret rotation

## License / ownership

Private — GR000KdZ / GR000KDZ_OFFICIAL
