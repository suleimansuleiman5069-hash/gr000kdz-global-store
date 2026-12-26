"""link marketplace orders to minimal Telegram identity

Revision ID: 20261226_0007
Revises: 20261226_0006
Create Date: 2026-12-26
"""

from alembic import op
import sqlalchemy as sa

revision = "20261226_0007"
down_revision = "20261226_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("telegram_id", sa.BigInteger(), nullable=True),
    )
    op.create_foreign_key(
        "fk_orders_telegram_id_telegram_users",
        "orders",
        "telegram_users",
        ["telegram_id"],
        ["telegram_id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_orders_telegram_id_created_at", "orders", ["telegram_id", "created_at"])
    op.execute("ALTER TABLE public.orders ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.orders FROM PUBLIC")
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.orders FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.orders FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT SELECT, INSERT, UPDATE ON TABLE public.orders TO service_role';
          END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_index("ix_orders_telegram_id_created_at", table_name="orders")
    op.drop_constraint("fk_orders_telegram_id_telegram_users", "orders", type_="foreignkey")
    op.drop_column("orders", "telegram_id")
