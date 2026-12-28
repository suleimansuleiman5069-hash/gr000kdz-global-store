"""create immutable provider configuration history

Revision ID: 20261228_0020
Revises: 20261228_0019
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261228_0020"
down_revision = "20261228_0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "integration_provider_config_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("provider_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("integration_providers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("config", postgresql.JSONB(), nullable=False),
        sa.Column("config_hash", sa.String(64), nullable=False),
        sa.Column("change_type", sa.String(24), nullable=False),
        sa.Column("changed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("provider_id", "version", name="uq_integration_provider_config_version"),
        sa.CheckConstraint("version > 0", name="integration_provider_config_version_positive_ck"),
        sa.CheckConstraint("change_type IN ('provider_created','config_updated','secret_rotated','rollback')", name="integration_provider_config_change_type_ck"),
    )
    op.create_index(
        "ix_integration_provider_config_versions_provider_created",
        "integration_provider_config_versions",
        ["provider_id", "created_at"],
    )
    op.execute("ALTER TABLE public.integration_provider_config_versions ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE public.integration_provider_config_versions FROM PUBLIC")
    op.execute("""
      DO $grant$
      BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
          REVOKE ALL ON TABLE public.integration_provider_config_versions FROM anon;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
          REVOKE ALL ON TABLE public.integration_provider_config_versions FROM authenticated;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
          REVOKE ALL ON TABLE public.integration_provider_config_versions FROM service_role;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
          REVOKE ALL ON TABLE public.integration_provider_config_versions FROM gr000kdz_app;
          CREATE POLICY integration_app_access ON public.integration_provider_config_versions
            FOR ALL TO gr000kdz_app USING (true) WITH CHECK (true);
          GRANT SELECT, INSERT ON integration_provider_config_versions TO gr000kdz_app;
        END IF;
      END;
      $grant$;
    """)


def downgrade() -> None:
    op.drop_table("integration_provider_config_versions")
