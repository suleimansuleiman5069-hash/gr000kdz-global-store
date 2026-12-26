"""add referral, loyalty, VIP and agent lifecycle tables

Revision ID: 20261226_0008
Revises: 20261226_0007
Create Date: 2026-12-26
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261226_0008"
down_revision = "20261226_0007"
branch_labels = None
depends_on = None


def _lock_down_table(table_name: str, *, mutable: bool = False) -> None:
    op.execute(f"ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY")
    op.execute(f"REVOKE ALL PRIVILEGES ON TABLE public.{table_name} FROM PUBLIC")
    op.execute(
        f"""
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.{table_name} FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.{table_name} FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT SELECT, INSERT{", UPDATE" if mutable else ""} ON TABLE public.{table_name} TO service_role';
          END IF;
        END $$;
        """
    )


def upgrade() -> None:
    op.execute("ALTER TABLE public.orders DROP CONSTRAINT IF EXISTS orders_guardian_status_ck")
    op.alter_column("orders", "status", server_default="CREATED")
    op.alter_column("orders", "payment_status", server_default="unpaid")
    op.create_check_constraint(
        "orders_guardian_status_ck",
        "orders",
        "status IN ('CREATED','PRICE_VALIDATED','PAYMENT_PENDING','PAYMENT_CONFIRMED','DIGITAL_DELIVERY_PENDING','SUPPLIER_SUBMITTED','PROCESSING','COMPLETED','FAILED','REFUND_PENDING','REFUNDED')",
    )
    op.execute("ALTER TABLE public.orders DROP CONSTRAINT IF EXISTS orders_payment_status_ck")
    op.create_check_constraint(
        "orders_payment_status_ck",
        "orders",
        "payment_status IN ('unpaid','pending','confirmed','failed','refunded')",
    )

    op.add_column("telegram_users", sa.Column("referral_code", sa.String(24), nullable=True))
    op.add_column("telegram_users", sa.Column("referred_by_telegram_id", sa.BigInteger(), nullable=True))
    op.add_column("telegram_users", sa.Column("vip_level", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("telegram_users", sa.Column("vip_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("telegram_users", sa.Column("agent_status", sa.String(16), nullable=False, server_default="none"))
    op.create_unique_constraint("uq_telegram_users_referral_code", "telegram_users", ["referral_code"])
    op.create_foreign_key(
        "fk_telegram_users_referred_by",
        "telegram_users", "telegram_users",
        ["referred_by_telegram_id"], ["telegram_id"], ondelete="RESTRICT",
    )
    op.create_check_constraint("telegram_users_vip_level_ck", "telegram_users", "vip_level BETWEEN 0 AND 3")
    op.create_check_constraint(
        "telegram_users_agent_status_ck", "telegram_users",
        "agent_status IN ('none','pending','approved','rejected')",
    )

    op.create_table(
        "referrals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("referrer_telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("referred_telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("referral_code", sa.String(24), nullable=False),
        sa.Column("x_follow_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("x_verification_reference", sa.String(255), nullable=True),
        sa.Column("facebook_follow_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("facebook_verification_reference", sa.String(255), nullable=True),
        sa.Column("first_purchase_order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("first_purchase_is_wholesale", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reward_points", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("qualified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("referred_telegram_id", name="uq_referrals_referred_user"),
        sa.CheckConstraint("status IN ('pending','qualified','rejected')", name="referrals_status_ck"),
        sa.CheckConstraint("referrer_telegram_id <> referred_telegram_id", name="referrals_not_self_ck"),
    )
    op.create_index("ix_referrals_referrer_status", "referrals", ["referrer_telegram_id", "status"])

    op.create_table(
        "loyalty_ledger_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("points_delta", sa.Integer(), nullable=False),
        sa.Column(
            "cycle_month", sa.String(7), nullable=False,
            server_default=sa.text("to_char(now() at time zone 'utc', 'YYYY-MM')"),
        ),
        sa.Column("entry_type", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="posted"),
        sa.Column("idempotency_key", sa.String(160), nullable=False),
        sa.Column("reference_type", sa.String(32), nullable=True),
        sa.Column("reference_id", sa.String(128), nullable=True),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("idempotency_key", name="uq_loyalty_entry_idempotency"),
        sa.CheckConstraint("points_delta <> 0", name="loyalty_points_nonzero_ck"),
        sa.CheckConstraint("status = 'posted'", name="loyalty_entry_posted_only_ck"),
        sa.CheckConstraint("cycle_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])    )
    op.create_index("ix_loyalty_entries_user_created", "loyalty_ledger_entries", ["telegram_id", "created_at"])

    op.create_table(
        "loyalty_monthly_notices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("cycle_month", sa.String(7), nullable=False),
        sa.Column("points_snapshot", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="sending"),
        sa.Column("last_error", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("telegram_id", "cycle_month", name="uq_loyalty_monthly_notice_user_cycle"),
        sa.CheckConstraint("points_snapshot > 0", name="loyalty_notice_positive_points_ck"),
        sa.CheckConstraint("status IN ('sending','sent','failed')", name="loyalty_notice_status_ck"),
        sa.CheckConstraint("cycle_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("reward_type", sa.String(24), nullable=False),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(4), nullable=False, server_default="USD"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("idempotency_key", sa.String(160), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("idempotency_key", name="uq_reward_redemption_idempotency"),
        sa.CheckConstraint("points > 0", name="reward_redemptions_positive_points_ck"),
        sa.CheckConstraint("amount_minor > 0", name="reward_redemptions_positive_amount_ck"),
        sa.CheckConstraint("reward_type IN ('discount','programming_credit','usdt')", name="reward_redemptions_type_ck"),
        sa.CheckConstraint("status IN ('pending','approved','rejected','fulfilled','cancelled')", name="reward_redemptions_status_ck"),
    )
    op.create_index("ix_reward_redemptions_user_created", "reward_redemptions", ["telegram_id", "created_at"])

    op.create_table(
        "digital_delivery_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("order_id", name="uq_digital_delivery_order"),
        sa.CheckConstraint("status IN ('pending','sending','sent','failed')", name="digital_delivery_status_ck"),
        sa.CheckConstraint("attempts >= 0", name="digital_delivery_attempts_ck"),
    )
    op.create_index(
        "ix_digital_delivery_status_created",
        "digital_delivery_outbox",
        ["status", "created_at"],
    )

    op.create_table(
        "agent_applications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("application_note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("telegram_id", name="uq_agent_applications_telegram_user"),
        sa.CheckConstraint("status IN ('pending','approved','rejected')", name="agent_applications_status_ck"),
    )

    _lock_down_table("telegram_users", mutable=True)
    _lock_down_table("referrals", mutable=True)
    _lock_down_table("loyalty_ledger_entries", mutable=False)
    _lock_down_table("reward_redemptions", mutable=True)
    _lock_down_table("agent_applications", mutable=True)
    _lock_down_table("digital_delivery_outbox", mutable=True)
    _lock_down_table("loyalty_monthly_notices", mutable=True)


def downgrade() -> None:
    for table in ("loyalty_monthly_notices", "digital_delivery_outbox", "agent_applications", "reward_redemptions", "loyalty_ledger_entries", "referrals"):
        op.drop_table(table)
    op.drop_constraint("orders_payment_status_ck", "orders", type_="check")
    op.drop_constraint("orders_guardian_status_ck", "orders", type_="check")
    op.drop_constraint("telegram_users_agent_status_ck", "telegram_users", type_="check")
    op.drop_constraint("telegram_users_vip_level_ck", "telegram_users", type_="check")
    op.drop_constraint("fk_telegram_users_referred_by", "telegram_users", type_="foreignkey")
    op.drop_constraint("uq_telegram_users_referral_code", "telegram_users", type_="unique")
    op.drop_column("telegram_users", "agent_status")
    op.drop_column("telegram_users", "vip_expires_at")
    op.drop_column("telegram_users", "vip_level")
    op.drop_column("telegram_users", "referred_by_telegram_id")
    op.drop_column("telegram_users", "referral_code")
", name="loyalty_cycle_month_format_ck"),
    )
    op.create_index("ix_loyalty_entries_user_created", "loyalty_ledger_entries", ["telegram_id", "created_at"])

    op.create_table(
        "reward_redemptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("reward_type", sa.String(24), nullable=False),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(4), nullable=False, server_default="USD"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("idempotency_key", sa.String(160), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("idempotency_key", name="uq_reward_redemption_idempotency"),
        sa.CheckConstraint("points > 0", name="reward_redemptions_positive_points_ck"),
        sa.CheckConstraint("amount_minor > 0", name="reward_redemptions_positive_amount_ck"),
        sa.CheckConstraint("reward_type IN ('discount','programming_credit','usdt')", name="reward_redemptions_type_ck"),
        sa.CheckConstraint("status IN ('pending','approved','rejected','fulfilled','cancelled')", name="reward_redemptions_status_ck"),
    )
    op.create_index("ix_reward_redemptions_user_created", "reward_redemptions", ["telegram_id", "created_at"])

    op.create_table(
        "digital_delivery_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("order_id", name="uq_digital_delivery_order"),
        sa.CheckConstraint("status IN ('pending','sending','sent','failed')", name="digital_delivery_status_ck"),
        sa.CheckConstraint("attempts >= 0", name="digital_delivery_attempts_ck"),
    )
    op.create_index(
        "ix_digital_delivery_status_created",
        "digital_delivery_outbox",
        ["status", "created_at"],
    )

    op.create_table(
        "agent_applications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("application_note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("telegram_id", name="uq_agent_applications_telegram_user"),
        sa.CheckConstraint("status IN ('pending','approved','rejected')", name="agent_applications_status_ck"),
    )

    _lock_down_table("telegram_users", mutable=True)
    _lock_down_table("referrals", mutable=True)
    _lock_down_table("loyalty_ledger_entries", mutable=False)
    _lock_down_table("reward_redemptions", mutable=True)
    _lock_down_table("agent_applications", mutable=True)
    _lock_down_table("digital_delivery_outbox", mutable=True)


def downgrade() -> None:
    for table in ("digital_delivery_outbox", "agent_applications", "reward_redemptions", "loyalty_ledger_entries", "referrals"):
        op.drop_table(table)
    op.drop_constraint("orders_payment_status_ck", "orders", type_="check")
    op.drop_constraint("orders_guardian_status_ck", "orders", type_="check")
    op.drop_constraint("telegram_users_agent_status_ck", "telegram_users", type_="check")
    op.drop_constraint("telegram_users_vip_level_ck", "telegram_users", type_="check")
    op.drop_constraint("fk_telegram_users_referred_by", "telegram_users", type_="foreignkey")
    op.drop_constraint("uq_telegram_users_referral_code", "telegram_users", type_="unique")
    op.drop_column("telegram_users", "agent_status")
    op.drop_column("telegram_users", "vip_expires_at")
    op.drop_column("telegram_users", "vip_level")
    op.drop_column("telegram_users", "referred_by_telegram_id")
    op.drop_column("telegram_users", "referral_code")
", name="loyalty_notice_cycle_month_format_ck"),
    )

    op.create_table(
        "reward_redemptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("reward_type", sa.String(24), nullable=False),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(4), nullable=False, server_default="USD"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("idempotency_key", sa.String(160), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("idempotency_key", name="uq_reward_redemption_idempotency"),
        sa.CheckConstraint("points > 0", name="reward_redemptions_positive_points_ck"),
        sa.CheckConstraint("amount_minor > 0", name="reward_redemptions_positive_amount_ck"),
        sa.CheckConstraint("reward_type IN ('discount','programming_credit','usdt')", name="reward_redemptions_type_ck"),
        sa.CheckConstraint("status IN ('pending','approved','rejected','fulfilled','cancelled')", name="reward_redemptions_status_ck"),
    )
    op.create_index("ix_reward_redemptions_user_created", "reward_redemptions", ["telegram_id", "created_at"])

    op.create_table(
        "digital_delivery_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("order_id", name="uq_digital_delivery_order"),
        sa.CheckConstraint("status IN ('pending','sending','sent','failed')", name="digital_delivery_status_ck"),
        sa.CheckConstraint("attempts >= 0", name="digital_delivery_attempts_ck"),
    )
    op.create_index(
        "ix_digital_delivery_status_created",
        "digital_delivery_outbox",
        ["status", "created_at"],
    )

    op.create_table(
        "agent_applications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("application_note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("telegram_id", name="uq_agent_applications_telegram_user"),
        sa.CheckConstraint("status IN ('pending','approved','rejected')", name="agent_applications_status_ck"),
    )

    _lock_down_table("telegram_users", mutable=True)
    _lock_down_table("referrals", mutable=True)
    _lock_down_table("loyalty_ledger_entries", mutable=False)
    _lock_down_table("reward_redemptions", mutable=True)
    _lock_down_table("agent_applications", mutable=True)
    _lock_down_table("digital_delivery_outbox", mutable=True)


def downgrade() -> None:
    for table in ("digital_delivery_outbox", "agent_applications", "reward_redemptions", "loyalty_ledger_entries", "referrals"):
        op.drop_table(table)
    op.drop_constraint("orders_payment_status_ck", "orders", type_="check")
    op.drop_constraint("orders_guardian_status_ck", "orders", type_="check")
    op.drop_constraint("telegram_users_agent_status_ck", "telegram_users", type_="check")
    op.drop_constraint("telegram_users_vip_level_ck", "telegram_users", type_="check")
    op.drop_constraint("fk_telegram_users_referred_by", "telegram_users", type_="foreignkey")
    op.drop_constraint("uq_telegram_users_referral_code", "telegram_users", type_="unique")
    op.drop_column("telegram_users", "agent_status")
    op.drop_column("telegram_users", "vip_expires_at")
    op.drop_column("telegram_users", "vip_level")
    op.drop_column("telegram_users", "referred_by_telegram_id")
    op.drop_column("telegram_users", "referral_code")
", name="loyalty_cycle_month_format_ck"),
    )
    op.create_index("ix_loyalty_entries_user_created", "loyalty_ledger_entries", ["telegram_id", "created_at"])

    op.create_table(
        "reward_redemptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("reward_type", sa.String(24), nullable=False),
        sa.Column("points", sa.Integer(), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(4), nullable=False, server_default="USD"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("idempotency_key", sa.String(160), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("idempotency_key", name="uq_reward_redemption_idempotency"),
        sa.CheckConstraint("points > 0", name="reward_redemptions_positive_points_ck"),
        sa.CheckConstraint("amount_minor > 0", name="reward_redemptions_positive_amount_ck"),
        sa.CheckConstraint("reward_type IN ('discount','programming_credit','usdt')", name="reward_redemptions_type_ck"),
        sa.CheckConstraint("status IN ('pending','approved','rejected','fulfilled','cancelled')", name="reward_redemptions_status_ck"),
    )
    op.create_index("ix_reward_redemptions_user_created", "reward_redemptions", ["telegram_id", "created_at"])

    op.create_table(
        "digital_delivery_outbox",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("order_id", name="uq_digital_delivery_order"),
        sa.CheckConstraint("status IN ('pending','sending','sent','failed')", name="digital_delivery_status_ck"),
        sa.CheckConstraint("attempts >= 0", name="digital_delivery_attempts_ck"),
    )
    op.create_index(
        "ix_digital_delivery_status_created",
        "digital_delivery_outbox",
        ["status", "created_at"],
    )

    op.create_table(
        "agent_applications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("application_note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("telegram_id", name="uq_agent_applications_telegram_user"),
        sa.CheckConstraint("status IN ('pending','approved','rejected')", name="agent_applications_status_ck"),
    )

    _lock_down_table("telegram_users", mutable=True)
    _lock_down_table("referrals", mutable=True)
    _lock_down_table("loyalty_ledger_entries", mutable=False)
    _lock_down_table("reward_redemptions", mutable=True)
    _lock_down_table("agent_applications", mutable=True)
    _lock_down_table("digital_delivery_outbox", mutable=True)


def downgrade() -> None:
    for table in ("digital_delivery_outbox", "agent_applications", "reward_redemptions", "loyalty_ledger_entries", "referrals"):
        op.drop_table(table)
    op.drop_constraint("orders_payment_status_ck", "orders", type_="check")
    op.drop_constraint("orders_guardian_status_ck", "orders", type_="check")
    op.drop_constraint("telegram_users_agent_status_ck", "telegram_users", type_="check")
    op.drop_constraint("telegram_users_vip_level_ck", "telegram_users", type_="check")
    op.drop_constraint("fk_telegram_users_referred_by", "telegram_users", type_="foreignkey")
    op.drop_constraint("uq_telegram_users_referral_code", "telegram_users", type_="unique")
    op.drop_column("telegram_users", "agent_status")
    op.drop_column("telegram_users", "vip_expires_at")
    op.drop_column("telegram_users", "vip_level")
    op.drop_column("telegram_users", "referred_by_telegram_id")
    op.drop_column("telegram_users", "referral_code")
