"""Store advisory hazard warning codes on product listings."""

import sqlalchemy as sa
from alembic import op

revision = "0009_product_hazard_warning"
down_revision = "0008_university_trades"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("hazard_warning_code", sa.String(32), nullable=True))


def downgrade() -> None:
    op.drop_column("products", "hazard_warning_code")
