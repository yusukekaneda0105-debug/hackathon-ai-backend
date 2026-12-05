"""Add skill listings, skill requests and product favorites."""

import sqlalchemy as sa
from alembic import op

revision = "0002_skills_and_favorites"
down_revision = "0001_marketplace"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "skills",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("seller_uid", sa.String(128, collation="utf8mb4_0900_bin"), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("price_type", sa.String(6), nullable=False),
        sa.Column("price_yen", sa.Integer(), nullable=True),
        sa.Column("delivery_mode", sa.String(9), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["seller_uid"], ["users.firebase_uid"]),
        sa.CheckConstraint("price_type IN ('fixed', 'hourly', 'quote')", name="ck_skills_price_type"),
        sa.CheckConstraint(
            "(price_yen IS NULL AND price_type = 'quote') OR price_yen > 0 AND price_yen IS NOT NULL",
            name="ck_skills_price",
        ),
        sa.CheckConstraint("delivery_mode IN ('online', 'on_campus', 'both')", name="ck_skills_delivery"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_table(
        "skill_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("skill_id", sa.Integer(), nullable=False),
        sa.Column("requester_uid", sa.String(128, collation="utf8mb4_0900_bin"), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(9), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["skill_id"], ["skills.id"]),
        sa.ForeignKeyConstraint(["requester_uid"], ["users.firebase_uid"]),
        sa.CheckConstraint(
            "status IN ('requested', 'accepted', 'declined', 'completed', 'cancelled')",
            name="ck_skill_requests_status",
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_table(
        "product_favorites",
        sa.Column("user_uid", sa.String(128, collation="utf8mb4_0900_bin"), primary_key=True),
        sa.Column("product_id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_uid"], ["users.firebase_uid"]),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"]),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )


def downgrade() -> None:
    op.drop_table("product_favorites")
    op.drop_table("skill_requests")
    op.drop_table("skills")
