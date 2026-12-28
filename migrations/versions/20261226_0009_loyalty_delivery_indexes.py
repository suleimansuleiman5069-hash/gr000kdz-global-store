"""index loyalty and digital delivery foreign keys

Revision ID: 20261226_0009
Revises: 20261226_0008
Create Date: 2026-12-26
"""
import sqlalchemy as sa
from alembic import op

revision = "20261226_0009"
down_revision = "20261226_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_digital_delivery_telegram_id",
        "digital_delivery_outbox",
        ["telegram_id"],
    )
    op.create_index(
        "ix_referrals_first_purchase_order_id",
        "referrals",
        ["first_purchase_order_id"],
        postgresql_where=sa.text("first_purchase_order_id IS NOT NULL"),
    )
    op.create_index(
        "ix_reward_redemptions_order_id",
        "reward_redemptions",
        ["order_id"],
        postgresql_where=sa.text("order_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_reward_redemptions_order_id", table_name="reward_redemptions")
    op.drop_index("ix_referrals_first_purchase_order_id", table_name="referrals")
    op.drop_index("ix_digital_delivery_telegram_id", table_name="digital_delivery_outbox")
