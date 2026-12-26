"""create core marketplace catalog and order entities

Revision ID: 20261226_0005
Revises: 20261226_0004
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261226_0005"
down_revision = "20261226_0004"
branch_labels = None
depends_on = None

PRODUCT_TYPES = (
    "'digital','physical','service','course','script','guide','telegram_account',"
    "'game_card','connectivity','mobile_topup','internet_topup','chat_service',"
    "'binance_service','subscription','software','other'"
)
ORDER_STATES = (
    "'CREATED','PRICE_VALIDATED','PAYMENT_PENDING','PAYMENT_CONFIRMED',"
    "'SUPPLIER_SUBMITTED','PROCESSING','COMPLETED','FAILED','REFUND_PENDING','REFUNDED'"
)


def _secure_table(table: str, grants: str) -> None:
    op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"REVOKE ALL PRIVILEGES ON TABLE public.{table} FROM PUBLIC")
    op.execute(
        f"""
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.{table} FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.{table} FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT {grants} ON TABLE public.{table} TO service_role';
          END IF;
        END $$;
        """
    )


def upgrade() -> None:
    op.create_table(
        "products",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("sku", sa.String(64), nullable=False, unique=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("product_type", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("base_price_minor", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("base_price_minor >= 0", name="products_nonnegative_price_ck"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="products_currency_ck"),
        sa.CheckConstraint(f"product_type IN ({PRODUCT_TYPES})", name="products_type_ck"),
        sa.CheckConstraint(
            "status IN ('draft','review','published','archived')",
            name="products_status_ck",
        ),
    )
    op.create_index("ix_products_status", "products", ["status"])
    op.create_index("ix_products_type_status", "products", ["product_type", "status"])

    op.create_table(
        "suppliers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("supplier_code", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("settlement_model", sa.String(32), nullable=False, server_default="post_sale"),
        sa.Column("reliability_score", sa.Numeric(5, 2), nullable=False, server_default="50.0"),
        sa.Column("cost_score", sa.Numeric(5, 2), nullable=False, server_default="50.0"),
        sa.Column("speed_score", sa.Numeric(5, 2), nullable=False, server_default="50.0"),
        sa.Column("quality_score", sa.Numeric(5, 2), nullable=False, server_default="50.0"),
        sa.Column("coverage_score", sa.Numeric(5, 2), nullable=False, server_default="50.0"),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("settlement_terms_documented", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "reliability_score BETWEEN 0 AND 100 AND cost_score BETWEEN 0 AND 100 "
            "AND speed_score BETWEEN 0 AND 100 AND quality_score BETWEEN 0 AND 100 "
            "AND coverage_score BETWEEN 0 AND 100",
            name="suppliers_score_range_ck",
        ),
    )
    op.create_index("ix_suppliers_active", "suppliers", ["active"])

    op.create_table(
        "orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("idempotency_key", sa.String(255), nullable=False, unique=True),
        sa.Column("product_sku", sa.String(64), sa.ForeignKey("products.sku", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("suppliers.id", ondelete="RESTRICT")),
        sa.Column("destination_country", sa.String(2), nullable=False),
        sa.Column("status", sa.String(48), nullable=False, server_default="PAYMENT_PENDING"),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("payment_status", sa.String(32), nullable=False, server_default="unpaid"),
        sa.Column("metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("amount_minor >= 0", name="orders_nonnegative_amount_ck"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="orders_currency_ck"),
        sa.CheckConstraint("destination_country ~ '^[A-Z]{2}$'", name="orders_country_ck"),
        sa.CheckConstraint(f"status IN ({ORDER_STATES})", name="orders_guardian_status_ck"),
        sa.CheckConstraint(
            "payment_status IN ('unpaid','pending','confirmed','failed','refunded')",
            name="orders_payment_status_ck",
        ),
    )
    op.create_index("ix_orders_status_created_at", "orders", ["status", "created_at"])
    op.create_index("ix_orders_destination_country", "orders", ["destination_country"])

    op.create_table(
        "digital_assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("asset_type", sa.String(32), nullable=False),
        sa.Column("storage_path", sa.Text()),
        sa.Column("content_hash", sa.String(128)),
        sa.Column("license_type", sa.String(64), nullable=False, server_default="original"),
        sa.Column("quality_passed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("rights_cleared", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("product_id", name="uq_digital_assets_product_id"),
        sa.CheckConstraint(
            "license_type IN ('original','commercially_licensed')",
            name="digital_assets_license_type_ck",
        ),
    )
    op.create_index("ix_digital_assets_asset_type", "digital_assets", ["asset_type"])

    _secure_table("products", "SELECT, INSERT, UPDATE")
    _secure_table("suppliers", "SELECT, INSERT, UPDATE")
    _secure_table("orders", "SELECT, INSERT, UPDATE")
    _secure_table("digital_assets", "SELECT, INSERT, UPDATE")


def downgrade() -> None:
    for table in ("digital_assets", "orders", "suppliers", "products"):
        op.execute(f"DROP TABLE IF EXISTS public.{table} CASCADE")
