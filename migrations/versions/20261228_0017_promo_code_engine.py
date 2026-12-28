"""create promo campaign, code and redemption engine

Revision ID: 20261228_0017
Revises: 20261228_0016
"""
from uuid import UUID as PyUUID

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261228_0017"
down_revision = "20261228_0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "promo_campaigns",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('draft','active','paused','completed')", name="promo_campaign_status_ck"),
        sa.CheckConstraint("starts_at < ends_at", name="promo_campaign_dates_ck"),
    )
    op.create_index("ix_promo_campaign_status_dates", "promo_campaigns", ["status", "starts_at", "ends_at"])
    op.create_table(
        "promo_codes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("campaign_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("promo_campaigns.id", ondelete="SET NULL")),
        sa.Column("discount_type", sa.String(8), nullable=False),
        sa.Column("discount_value", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("min_order_minor", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("max_discount_minor", sa.BigInteger()),
        sa.Column("max_total_uses", sa.Integer()),
        sa.Column("max_uses_per_user", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("scope", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("code ~ '^[A-Z0-9_-]{4,32}$'", name="promo_code_format_ck"),
        sa.CheckConstraint("discount_type IN ('percent','fixed')", name="promo_discount_type_ck"),
        sa.CheckConstraint("(discount_type = 'percent' AND discount_value BETWEEN 1 AND 10000) OR (discount_type = 'fixed' AND discount_value > 0)", name="promo_discount_value_ck"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="promo_currency_ck"),
        sa.CheckConstraint("min_order_minor >= 0", name="promo_min_order_ck"),
        sa.CheckConstraint("max_discount_minor IS NULL OR max_discount_minor > 0", name="promo_max_discount_ck"),
        sa.CheckConstraint("max_total_uses IS NULL OR max_total_uses > 0", name="promo_total_uses_ck"),
        sa.CheckConstraint("max_uses_per_user > 0", name="promo_user_uses_ck"),
        sa.CheckConstraint("starts_at < expires_at", name="promo_code_dates_ck"),
        sa.CheckConstraint("status IN ('draft','active','paused','expired')", name="promo_code_status_ck"),
    )
    op.create_index("ix_promo_codes_status_expiry", "promo_codes", ["status", "expires_at"])
    op.create_index("ix_promo_codes_campaign", "promo_codes", ["campaign_id"])
    op.create_table(
        "promo_redemptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("promo_code_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("promo_codes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("idempotency_key", sa.String(255), nullable=False, unique=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="reserved"),
        sa.Column("discount_minor", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("promo_code_id", "order_id", name="uq_promo_redemption_code_order"),
        sa.CheckConstraint("status IN ('reserved','consumed','released','refunded')", name="promo_redemption_status_ck"),
        sa.CheckConstraint("discount_minor >= 0", name="promo_redemption_discount_ck"),
    )
    op.create_index("ix_promo_redemptions_code_status", "promo_redemptions", ["promo_code_id", "status"])
    op.create_index("ix_promo_redemptions_user_code_status", "promo_redemptions", ["telegram_id", "promo_code_id", "status"])
    op.execute("""
      DO $promo$
      DECLARE
        table_name text;
        db_role text;
      BEGIN
        FOREACH table_name IN ARRAY ARRAY['promo_campaigns','promo_codes','promo_redemptions'] LOOP
          EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', table_name);
          EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC', table_name);
          FOREACH db_role IN ARRAY ARRAY['anon','authenticated','service_role','gr000kdz_app'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = db_role) THEN
              EXECUTE format('REVOKE ALL ON TABLE public.%I FROM %I', table_name, db_role);
            END IF;
          END LOOP;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
            EXECUTE format('CREATE POLICY promo_app_access ON public.%I FOR ALL TO gr000kdz_app USING (true) WITH CHECK (true)', table_name);
          END IF;
        END LOOP;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
          GRANT SELECT, INSERT, UPDATE ON promo_campaigns, promo_codes, promo_redemptions TO gr000kdz_app;
        END IF;
      END;
      $promo$;
    """)


def downgrade() -> None:
    op.drop_table("promo_redemptions")
    op.drop_table("promo_codes")
    op.drop_table("promo_campaigns")
