"""Add persistent customer support tickets and notification delivery history.

Revision ID: 20261228_0023
Revises: 20261228_0022
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261228_0023"
down_revision = "20261228_0022"
branch_labels = None
depends_on = None


def _secure_table(table: str, policy: str, grants: str) -> None:
    op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"REVOKE ALL ON TABLE public.{table} FROM PUBLIC")
    op.execute(f"""
      DO $secure$
      BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
          REVOKE ALL ON TABLE public.{table} FROM anon;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
          REVOKE ALL ON TABLE public.{table} FROM authenticated;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
          REVOKE ALL ON TABLE public.{table} FROM service_role;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
          REVOKE ALL ON TABLE public.{table} FROM gr000kdz_app;
          {grants};
          CREATE POLICY {policy} ON public.{table}
            FOR ALL TO gr000kdz_app USING (true) WITH CHECK (true);
        END IF;
      END;
      $secure$;
    """)


def upgrade() -> None:
    op.create_table(
        "support_tickets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("orders.id", ondelete="RESTRICT")),
        sa.Column("subject", sa.String(160), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="open"),
        sa.Column("priority", sa.String(16), nullable=False, server_default="normal"),
        sa.Column("assigned_admin_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT")),
        sa.Column("last_message_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('open','in_progress','waiting_customer','resolved','closed')", name="support_ticket_status_ck"),
        sa.CheckConstraint("priority IN ('low','normal','high','urgent')", name="support_ticket_priority_ck"),
    )
    op.create_index("ix_support_tickets_status_updated", "support_tickets", ["status", "updated_at"])
    op.create_index("ix_support_tickets_customer_created", "support_tickets", ["telegram_id", "created_at"])

    op.create_table(
        "support_ticket_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("ticket_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("support_tickets.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("sender_type", sa.String(16), nullable=False),
        sa.Column("sender_telegram_id", sa.BigInteger()),
        sa.Column("admin_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT")),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("sender_type IN ('customer','admin','system')", name="support_ticket_message_sender_ck"),
        sa.CheckConstraint("length(body) BETWEEN 1 AND 3500", name="support_ticket_message_body_ck"),
        sa.CheckConstraint(
            "(sender_type = 'customer' AND sender_telegram_id IS NOT NULL AND admin_user_id IS NULL) "
            "OR (sender_type = 'admin' AND admin_user_id IS NOT NULL AND sender_telegram_id IS NULL) "
            "OR (sender_type = 'system' AND sender_telegram_id IS NULL AND admin_user_id IS NULL)",
            name="support_ticket_message_actor_ck",
        ),
    )
    op.create_index("ix_support_ticket_messages_ticket_created", "support_ticket_messages", ["ticket_id", "created_at"])

    op.create_table(
        "notification_deliveries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("idempotency_key", sa.String(255), nullable=False),
        sa.Column("recipient_telegram_id", sa.BigInteger(), sa.ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False, server_default="telegram"),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("error_code", sa.String(128)),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("idempotency_key", name="uq_notification_delivery_idempotency"),
        sa.CheckConstraint("channel = 'telegram'", name="notification_delivery_channel_ck"),
        sa.CheckConstraint("status IN ('pending','sent','failed','unknown')", name="notification_delivery_status_ck"),
        sa.CheckConstraint("attempt_count >= 1", name="notification_delivery_attempt_count_ck"),
    )
    op.create_index("ix_notification_deliveries_status_created", "notification_deliveries", ["status", "created_at"])
    op.create_index("ix_notification_deliveries_recipient_created", "notification_deliveries", ["recipient_telegram_id", "created_at"])

    _secure_table("support_tickets", "support_tickets_gr000kdz_app_all", "GRANT SELECT, INSERT, UPDATE ON public.support_tickets TO gr000kdz_app")
    _secure_table("support_ticket_messages", "support_ticket_messages_gr000kdz_app_all", "GRANT SELECT, INSERT ON public.support_ticket_messages TO gr000kdz_app")
    _secure_table("notification_deliveries", "notification_deliveries_gr000kdz_app_all", "GRANT SELECT, INSERT, UPDATE ON public.notification_deliveries TO gr000kdz_app")


def downgrade() -> None:
    op.drop_index("ix_notification_deliveries_recipient_created", table_name="notification_deliveries")
    op.drop_index("ix_notification_deliveries_status_created", table_name="notification_deliveries")
    op.drop_table("notification_deliveries")
    op.drop_index("ix_support_ticket_messages_ticket_created", table_name="support_ticket_messages")
    op.drop_table("support_ticket_messages")
    op.drop_index("ix_support_tickets_customer_created", table_name="support_tickets")
    op.drop_index("ix_support_tickets_status_updated", table_name="support_tickets")
    op.drop_table("support_tickets")
