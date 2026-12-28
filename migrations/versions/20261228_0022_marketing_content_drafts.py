"""Create approval-gated Telegram marketing content drafts.

Revision ID: 20261228_0022
Revises: 20261228_0021
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261228_0022"
down_revision = "20261228_0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "marketing_content_drafts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("channel_username", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="draft"),
        sa.Column("provider_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("integration_providers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("approval_request_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_approval_requests.id", ondelete="RESTRICT")),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("publish_attempted_at", sa.DateTime(timezone=True)),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("telegram_message_id", sa.BigInteger()),
        sa.Column("publish_error_code", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('draft','approved','publishing','published','publish_unknown','rejected')",
            name="marketing_content_draft_status_ck",
        ),
        sa.CheckConstraint("length(content) BETWEEN 1 AND 3500", name="marketing_content_draft_content_length_ck"),
        sa.UniqueConstraint("approval_request_id", name="uq_marketing_draft_approval_request"),
    )
    op.create_index(
        "ix_marketing_content_drafts_status_created",
        "marketing_content_drafts",
        ["status", "created_at"],
    )
    op.execute("ALTER TABLE public.marketing_content_drafts ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE public.marketing_content_drafts FROM PUBLIC")
    op.execute("""
      DO $marketing$
      BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
          REVOKE ALL ON TABLE public.marketing_content_drafts FROM anon;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
          REVOKE ALL ON TABLE public.marketing_content_drafts FROM authenticated;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
          REVOKE ALL ON TABLE public.marketing_content_drafts FROM service_role;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
          REVOKE ALL ON TABLE public.marketing_content_drafts FROM gr000kdz_app;
          GRANT SELECT, INSERT, UPDATE ON public.marketing_content_drafts TO gr000kdz_app;
          CREATE POLICY marketing_app_access ON public.marketing_content_drafts
            FOR ALL TO gr000kdz_app USING (true) WITH CHECK (true);
        END IF;
      END;
      $marketing$;
    """)


def downgrade() -> None:
    op.drop_index("ix_marketing_content_drafts_status_created", table_name="marketing_content_drafts")
    op.drop_table("marketing_content_drafts")
