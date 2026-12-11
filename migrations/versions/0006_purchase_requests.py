"""Add delivery methods and simulated purchase requests."""

import sqlalchemy as sa
from alembic import op

revision = "0006_purchase_requests"
down_revision = "0005_skill_withdrawal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "products",
        sa.Column(
            "delivery_methods",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("(JSON_ARRAY('campus_meetup'))"),
        ),
    )
    uid = sa.String(128, collation="utf8mb4_0900_bin")
    op.create_table(
        "product_purchase_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id"), nullable=False),
        sa.Column("buyer_uid", uid, sa.ForeignKey("users.firebase_uid"), nullable=False),
        sa.Column("purchase_id", sa.Integer(), sa.ForeignKey("purchases.id")),
        sa.Column("price_yen", sa.Integer(), nullable=False),
        sa.Column("requested_methods", sa.JSON(), nullable=False),
        sa.Column("selected_method", sa.String(16)),
        sa.Column("status", sa.String(9), nullable=False),
        sa.Column(
            "pending_product_id",
            sa.Integer(),
            sa.Computed("CASE WHEN status = 'pending' THEN product_id ELSE NULL END", persisted=True),
        ),
        sa.Column("shipping_destination", sa.JSON()),
        sa.Column("shipping_parcel", sa.JSON()),
        sa.Column("shipping_quote", sa.JSON()),
        sa.Column("shipping_status", sa.String(24)),
        sa.Column("mock_tracking_number", sa.String(32)),
        sa.Column("settlement", sa.JSON()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("pending_product_id", name="uq_product_purchase_requests_pending"),
        sa.UniqueConstraint("purchase_id", name="uq_product_purchase_requests_purchase"),
        sa.CheckConstraint(
            "status IN ('pending', 'purchased', 'rejected', 'cancelled')",
            name="ck_product_purchase_requests_status",
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )


def downgrade() -> None:
    op.drop_table("product_purchase_requests")
    op.drop_column("products", "delivery_methods")
