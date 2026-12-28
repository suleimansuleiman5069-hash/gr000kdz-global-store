"""Pin Admin trigger function search paths.

Revision ID: 20261228_0026
Revises: 20261228_0025
"""
from alembic import op

revision = "20261228_0026"
down_revision = "20261228_0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER FUNCTION public.reject_admin_audit_mutation() SET search_path = pg_catalog")
    op.execute("ALTER FUNCTION public.reject_admin_approval_payload_mutation() SET search_path = pg_catalog")


def downgrade() -> None:
    op.execute("ALTER FUNCTION public.reject_admin_audit_mutation() RESET search_path")
    op.execute("ALTER FUNCTION public.reject_admin_approval_payload_mutation() RESET search_path")
