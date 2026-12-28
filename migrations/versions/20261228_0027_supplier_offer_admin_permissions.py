"""Grant controlled supplier-offer administration to the application role.

Revision ID: 20261228_0027
Revises: 20261228_0026
"""
from alembic import op

revision = "20261228_0027"
down_revision = "20261228_0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
      DO $grant_supplier_admin$
      BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
          EXECUTE 'GRANT SELECT, INSERT, UPDATE ON public.supplier_offers TO gr000kdz_app';
          EXECUTE 'REVOKE DELETE ON public.supplier_offers FROM gr000kdz_app';
        END IF;
      END;
      $grant_supplier_admin$;
    """)


def downgrade() -> None:
    op.execute("""
      DO $revoke_supplier_admin$
      BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
          EXECUTE 'REVOKE INSERT, UPDATE ON public.supplier_offers FROM gr000kdz_app';
          EXECUTE 'GRANT SELECT ON public.supplier_offers TO gr000kdz_app';
        END IF;
      END;
      $revoke_supplier_admin$;
    """)
