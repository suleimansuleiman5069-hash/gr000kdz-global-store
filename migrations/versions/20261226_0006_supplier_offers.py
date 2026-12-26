"""add verified supplier offer registry

Revision ID: 20261226_0006
Revises: 20261226_0005
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261226_0006"
down_revision = "20261226_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "supplier_offers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "supplier_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("suppliers.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("products.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("supplier_offer_code", sa.String(128), nullable=False),
        sa.Column("supplier_reference", sa.String(128)),
        sa.Column("supplier_cost_minor", sa.BigInteger(), nullable=False),
        sa.Column("shipping_cost_minor", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("mandatory_fees_minor", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("availability_scope", sa.String(16), nullable=False),
        sa.Column(
            "available_countries",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "excluded_countries",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("lead_time_seconds", sa.Integer()),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("verification_reference", sa.String(128)),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column(
            "metadata",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("supplier_id", "supplier_offer_code", name="uq_supplier_offer_code"),
        sa.CheckConstraint(
            "supplier_cost_minor > 0 AND shipping_cost_minor >= 0 AND mandatory_fees_minor >= 0",
            name="supplier_offers_positive_costs_ck",
        ),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="supplier_offers_currency_ck"),
        sa.CheckConstraint(
            "availability_scope IN ('worldwide', 'countries')",
            name="supplier_offers_availability_scope_ck",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(available_countries) = 'array' AND jsonb_typeof(excluded_countries) = 'array' AND CASE WHEN availability_scope = 'countries' THEN jsonb_array_length(available_countries) > 0 ELSE TRUE END",
            name="supplier_offers_country_allowlist_ck",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'verified', 'disabled')",
            name="supplier_offers_status_ck",
        ),
    )
    op.create_index(
        "ix_supplier_offers_product_status", "supplier_offers", ["product_id", "status"]
    )
    op.create_index(
        "ix_supplier_offers_supplier_status", "supplier_offers", ["supplier_id", "status"]
    )
    op.execute("ALTER TABLE public.supplier_offers ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.supplier_offers FROM PUBLIC")
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.supplier_offers FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.supplier_offers FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT SELECT, INSERT, UPDATE ON TABLE public.supplier_offers TO service_role';
          END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_index("ix_supplier_offers_supplier_status", table_name="supplier_offers")
    op.drop_index("ix_supplier_offers_product_status", table_name="supplier_offers")
    op.drop_table("supplier_offers")
