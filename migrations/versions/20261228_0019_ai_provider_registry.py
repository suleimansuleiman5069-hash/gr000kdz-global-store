"""Allow AI provider integrations in the encrypted provider registry.

Revision ID: 20261228_0019
Revises: 20261228_0018
"""
from alembic import op

revision = "20261228_0019"
down_revision = "20261228_0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "integration_provider_category_ck",
        "integration_providers",
        type_="check",
    )
    op.create_check_constraint(
        "integration_provider_category_ck",
        "integration_providers",
        "category IN ('payment','supplier','ai')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "integration_provider_category_ck",
        "integration_providers",
        type_="check",
    )
    op.create_check_constraint(
        "integration_provider_category_ck",
        "integration_providers",
        "category IN ('payment','supplier')",
    )
