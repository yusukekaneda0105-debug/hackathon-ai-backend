"""Create users, products and purchases."""

import sqlalchemy as sa
from alembic import op

revision = "0001_marketplace"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("firebase_uid", sa.String(128, collation="utf8mb4_0900_bin"), primary_key=True),
        sa.Column("email", sa.String(320), nullable=True),
        sa.Column("display_name", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("seller_uid", sa.String(128, collation="utf8mb4_0900_bin"), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("brand", sa.String(80), nullable=True),
        sa.Column("condition", sa.String(8), nullable=False),
        sa.Column("price_yen", sa.Integer(), nullable=False),
        sa.Column("image_url", sa.String(2083), nullable=True),
        sa.Column("status", sa.String(9), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["seller_uid"], ["users.firebase_uid"]),
        sa.CheckConstraint("`condition` IN ('like_new', 'good', 'fair')", name="ck_products_condition"),
        sa.CheckConstraint("status IN ('available', 'sold')", name="ck_products_status"),
        sa.CheckConstraint("price_yen > 0", name="ck_products_price"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_table(
        "purchases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("buyer_uid", sa.String(128, collation="utf8mb4_0900_bin"), nullable=False),
        sa.Column("purchased_at", sa.DateTime(), nullable=False),
        sa.Column("price_yen", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"]),
        sa.ForeignKeyConstraint(["buyer_uid"], ["users.firebase_uid"]),
        sa.UniqueConstraint("product_id", name="uq_purchases_product_id"),
        sa.CheckConstraint("price_yen > 0", name="ck_purchases_price"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )


def downgrade() -> None:
    op.drop_table("purchases")
    op.drop_table("products")
    op.drop_table("users")
