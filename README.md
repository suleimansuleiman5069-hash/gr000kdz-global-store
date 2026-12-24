# GR000KdZ Global Store

Infrastructure foundation for a modular, zero-inventory cross-border store.

## Scope and current activation status

This repository currently provides a FastAPI modular monolith, a Telegram bot, PostgreSQL persistence primitives, and local Docker Compose development.

The public catalog exposes only active products persisted in PostgreSQL. Product writes remain disabled until supplier/admin authorization and inventory controls are implemented.

The following business-critical integrations remain **disabled / not implemented**: NOWPayments checkout and IPN webhooks, supplier fulfillment, shipping execution, and payment-gated order creation. Do not treat an HTTP response, local validation, or configured environment variable as evidence of a completed payment.

## Architecture

- FastAPI modular monolith
- Telegram bot through aiogram
- PostgreSQL with async SQLAlchemy and Alembic
- Docker Compose for local development
- Zero inventory: suppliers own stock and fulfill after customer sale
- Supplier settlement is post-sale only
- Supplier-to-country matching and a minimum-profit pricing engine
- Initial idempotency, audit-event, and ledger schema primitives

## Quick start

```bash
cp .env.example .env
# For local Compose, keep DATABASE_URL pointed at the postgres service.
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

## Production configuration

Inject secrets through the deployment platform's protected environment / secret store. Never commit `.env` or print secret values. The application reads `DATABASE_URL`, `TELEGRAM_BOT_TOKEN`, `NOWPAYMENTS_API_KEY`, `NOWPAYMENTS_IPN_SECRET`, and `JWT_SIGNING_KEY` from its process environment.

The NOWPayments variables are configuration placeholders only; no checkout client, IPN signature verifier, payment state machine, or provider reconciliation is implemented yet. A configured secret does not activate a payment integration. Do not enable supplier fulfillment until a verified provider payment state is durably recorded and checked in the same transactional order workflow.

Production startup requires a configured database URL and a JWT signing key of at least 32 characters. Use separate least-privilege database roles for application and migration operations.
