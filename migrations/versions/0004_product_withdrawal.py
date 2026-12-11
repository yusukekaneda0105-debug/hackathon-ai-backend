"""Add a soft-withdrawal timestamp to products."""

import sqlalchemy as sa
from alembic import op

revision = "0004_product_withdrawal"
down_revision = "0003_skill_edit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("withdrawn_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("products", "withdrawn_at")
