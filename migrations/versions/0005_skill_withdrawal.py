"""Add a soft-withdrawal timestamp to skills."""

import sqlalchemy as sa
from alembic import op

revision = "0005_skill_withdrawal"
down_revision = "0004_product_withdrawal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("skills", sa.Column("withdrawn_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("skills", "withdrawn_at")
