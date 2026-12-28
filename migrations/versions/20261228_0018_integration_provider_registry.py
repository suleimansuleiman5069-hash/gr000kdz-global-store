"""create integration provider registry and encrypted secret vault

Revision ID: 20261228_0018
Revises: 20261228_0017
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261228_0018"
down_revision = "20261228_0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "integration_providers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("provider_code", sa.String(64), nullable=False),
        sa.Column("display_name", sa.String(128), nullable=False),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("adapter_code", sa.String(64), nullable=False),
        sa.Column("environment", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("config_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("config", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("provider_code", "environment", name="uq_integration_provider_environment"),
        sa.CheckConstraint("category IN ('payment','supplier')", name="integration_provider_category_ck"),
        sa.CheckConstraint("environment IN ('sandbox','production')", name="integration_provider_environment_ck"),
        sa.CheckConstraint("status IN ('draft','tested','active','disabled')", name="integration_provider_status_ck"),
    )
    op.create_index("ix_integration_providers_category_status", "integration_providers", ["category", "status"])
    op.create_table(
        "integration_secrets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("provider_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("integration_providers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("secret_name", sa.String(64), nullable=False),
        sa.Column("ciphertext", sa.Text(), nullable=False),
        sa.Column("key_version", sa.String(16), nullable=False, server_default="v1"),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("provider_id", "secret_name", name="uq_integration_secret_name"),
        sa.CheckConstraint("secret_name ~ '^[A-Z][A-Z0-9_]{1,63}$'", name="integration_secret_name_ck"),
    )
    op.create_table(
        "integration_test_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("provider_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("integration_providers.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("test_code", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("config_hash", sa.String(64), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("executed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('passed','failed')", name="integration_test_run_status_ck"),
    )
    op.create_index("ix_integration_test_runs_provider_created", "integration_test_runs", ["provider_id", "created_at"])
    op.execute("""
      DO $integration$
      DECLARE table_name text; db_role text;
      BEGIN
        FOREACH table_name IN ARRAY ARRAY['integration_providers','integration_secrets','integration_test_runs'] LOOP
          EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', table_name);
          EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC', table_name);
          FOREACH db_role IN ARRAY ARRAY['anon','authenticated','service_role','gr000kdz_app'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = db_role) THEN
              EXECUTE format('REVOKE ALL ON TABLE public.%I FROM %I', table_name, db_role);
            END IF;
          END LOOP;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
            EXECUTE format('CREATE POLICY integration_app_access ON public.%I FOR ALL TO gr000kdz_app USING (true) WITH CHECK (true)', table_name);
          END IF;
        END LOOP;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
          GRANT SELECT, INSERT, UPDATE ON integration_providers, integration_secrets TO gr000kdz_app;
          GRANT SELECT, INSERT ON integration_test_runs TO gr000kdz_app;
        END IF;
      END;
      $integration$;
    """)


def downgrade() -> None:
    op.drop_table("integration_test_runs")
    op.drop_table("integration_secrets")
    op.drop_table("integration_providers")
