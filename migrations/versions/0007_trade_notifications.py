"""Add skill favorites, trade notifications and goods completion timestamps."""

import sqlalchemy as sa
from alembic import op

revision = "0007_trade_notifications"
down_revision = "0006_purchase_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("product_purchase_requests", sa.Column("completed_at", sa.DateTime()))
    uid = sa.String(128, collation="utf8mb4_0900_bin")
    op.create_table(
        "skill_favorites",
        sa.Column("user_uid", uid, sa.ForeignKey("users.firebase_uid"), primary_key=True),
        sa.Column("skill_id", sa.Integer(), sa.ForeignKey("skills.id"), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_table(
        "trade_notifications",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("recipient_uid", uid, sa.ForeignKey("users.firebase_uid"), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("request_id", sa.Integer(), nullable=False),
        sa.Column("event", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("read_at", sa.DateTime()),
        sa.UniqueConstraint("kind", "request_id", "event", name="uq_trade_notifications_event"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index(
        "ix_trade_notifications_recipient_unread", "trade_notifications", ["recipient_uid", "read_at"]
    )


def downgrade() -> None:
    op.drop_table("trade_notifications")
    op.drop_table("skill_favorites")
    op.drop_column("product_purchase_requests", "completed_at")
