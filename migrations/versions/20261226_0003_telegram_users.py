"""store minimal Telegram user identity

Revision ID: 20261226_0004
Revises: 20261226_0003
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op

revision = "20261226_0004"
down_revision = "20261226_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "telegram_users",
        sa.Column("telegram_id", sa.BigInteger(), primary_key=True),
        sa.Column("username", sa.String(64), nullable=True),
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
        sa.CheckConstraint("telegram_id > 0", name="telegram_users_positive_id_ck"),
    )
    op.execute("ALTER TABLE public.telegram_users ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.telegram_users FROM PUBLIC")
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.telegram_users FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL PRIVILEGES ON TABLE public.telegram_users FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT SELECT, INSERT, UPDATE ON TABLE public.telegram_users TO service_role';
          END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("telegram_users")
