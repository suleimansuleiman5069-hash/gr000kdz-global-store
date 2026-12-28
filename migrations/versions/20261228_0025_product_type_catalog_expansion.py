"""Expand the product type constraint to the complete global catalog taxonomy.

Revision ID: 20261228_0025
Revises: 20261228_0024
"""
from alembic import op

revision = "20261228_0025"
down_revision = "20261228_0024"
branch_labels = None
depends_on = None

_PRODUCT_TYPES = (
    "'digital','physical','service','course','script','guide','telegram_account',"
    "'game_card','connectivity','mobile_topup','internet_topup','chat_service',"
    "'binance_service','subscription','software','other'"
)


def upgrade() -> None:
    op.execute("""
      DO $catalog$
      BEGIN
        ALTER TABLE public.products DROP CONSTRAINT IF EXISTS products_product_type_check;
        ALTER TABLE public.products DROP CONSTRAINT IF EXISTS products_type_ck;
        ALTER TABLE public.products
          ADD CONSTRAINT products_type_ck
          CHECK (product_type IN (
            'digital','physical','service','course','script','guide','telegram_account',
            'game_card','connectivity','mobile_topup','internet_topup','chat_service',
            'binance_service','subscription','software','other'
          ));
      END;
      $catalog$;
    """)


def downgrade() -> None:
    op.execute("""
      DO $catalog$
      BEGIN
        IF EXISTS (
          SELECT 1 FROM public.products
          WHERE product_type NOT IN ('digital','physical','service','course','script')
        ) THEN
          RAISE EXCEPTION 'Cannot downgrade: products use expanded product types';
        END IF;
        ALTER TABLE public.products DROP CONSTRAINT IF EXISTS products_type_ck;
        ALTER TABLE public.products
          ADD CONSTRAINT products_product_type_check
          CHECK (product_type IN ('digital','physical','service','course','script'));
      END;
      $catalog$;
    """)
