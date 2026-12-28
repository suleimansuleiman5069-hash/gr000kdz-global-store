"""Add least-privilege Admin Bot permissions for support and notifications.

Revision ID: 20261228_0024
Revises: 20261228_0023
"""
from alembic import op

revision = "20261228_0024"
down_revision = "20261228_0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
      INSERT INTO public.admin_permissions (code, description)
      VALUES
        ('support.read', 'Read customer support tickets and message history'),
        ('support.manage', 'Reply to, assign, prioritize, and close support tickets'),
        ('notifications.read', 'Read notification delivery status and history')
      ON CONFLICT (code) DO NOTHING
    """)
    op.execute("""
      INSERT INTO public.admin_role_permissions (role_id, permission_code)
      SELECT r.id, p.code
      FROM public.admin_roles r
      CROSS JOIN public.admin_permissions p
      WHERE r.code IN ('super_admin', 'operations_admin')
        AND p.code IN ('support.read', 'support.manage', 'notifications.read')
      ON CONFLICT (role_id, permission_code) DO NOTHING
    """)


def downgrade() -> None:
    op.execute("""
      DELETE FROM public.admin_role_permissions
      WHERE permission_code IN ('support.read', 'support.manage', 'notifications.read')
    """)
    op.execute("""
      DELETE FROM public.admin_permissions
      WHERE code IN ('support.read', 'support.manage', 'notifications.read')
    """)
