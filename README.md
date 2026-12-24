# GR000KdZ Global Store

Infrastructure foundation for a modular, zero-inventory cross-border store.

## Scope

This repository implements the platform skeleton only. It does not execute payments, create supplier
debts, purchase inventory, ship orders, or expose a public production service.

## Architecture

- FastAPI modular monolith
- Telegram bot through aiogram
- PostgreSQL with async SQLAlchemy and Alembic
- Docker Compose for local development
- Zero inventory: suppliers own stock and fulfill after customer sale
- Supplier settlement is post-sale only
- Supplier-to-country matching and a minimum-profit pricing engine
- Idempotency, audit events, least-privilege identities, and double-entry ledger primitives

## Quick start

```bash
cp .env.example .env
docker compose up --build
```

API: `http://localhost:8000`
Liveness: `http://localhost:8000/health`
Database readiness: `http://localhost:8000/health/ready`
Public catalog: `http://localhost:8000/products`
OpenAPI: `http://localhost:8000/docs`

## Local Python setup

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
pytest -q
ruff check .
```

## Operations

Database migrations:

```bash
alembic upgrade head
```

Telegram bot (requires `TELEGRAM_BOT_TOKEN`):

```bash
python -m app.telegram_bot
```

## Security

Use an external secrets manager in deployed environments. `.env.example` contains placeholders only.
No secret should be committed to Git. Deployments must assign separate database roles and API identities
with least privilege. Payment and shipping integrations are intentionally not implemented.
