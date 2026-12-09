"""Add skill image references and request terms snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0003_skill_edit"
down_revision = "0002_skills_and_favorites"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("skills", sa.Column("image_path", sa.String(255), nullable=True))
    op.add_column("skill_requests", sa.Column("skill_snapshot", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("skill_requests", "skill_snapshot")
    op.drop_column("skills", "image_path")
