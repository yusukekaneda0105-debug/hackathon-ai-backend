"""Add demo universities, staged fulfillment and private trade messages."""

import sqlalchemy as sa
from alembic import op

revision = "0008_university_trades"
down_revision = "0007_trade_notifications"
branch_labels = None
depends_on = None

OPTIONS = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}
UID = sa.String(128, collation="utf8mb4_0900_bin")


def upgrade():
    universities = op.create_table(
        "universities", sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False), **OPTIONS,
    )
    points = op.create_table(
        "meetup_points", sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("university_id", sa.Integer, sa.ForeignKey("universities.id"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False), **OPTIONS,
    )
    op.bulk_insert(universities, [{"id": 1, "name": "東京大学"}, {"id": 2, "name": "デモ大学（架空）"}])
    op.bulk_insert(points, [
        {"id": (university - 1) * 5 + point, "university_id": university, "name": f"地点{point}"}
        for university in (1, 2) for point in range(1, 6)
    ])
    for table in ("users", "products", "skills"):
        op.add_column(table, sa.Column("university_id", sa.Integer))
        op.create_foreign_key(f"fk_{table}_university", table, "universities", ["university_id"], ["id"])
    for table in ("products", "skills"):
        op.add_column(table, sa.Column("is_global", sa.Boolean, nullable=False, server_default=sa.false()))
    for table in ("product_purchase_requests", "skill_requests"):
        op.add_column(table, sa.Column("cross_campus_allowed", sa.Boolean, nullable=False, server_default=sa.false()))
    for name in ("approved_at", "paid_at", "box_deposited_at"):
        op.add_column("product_purchase_requests", sa.Column(name, sa.DateTime))
    for name in ("buyer_meetup", "seller_meetup"):
        op.add_column("product_purchase_requests", sa.Column(name, sa.JSON))
    op.add_column("product_purchase_requests", sa.Column("meetup_revision", sa.Integer, nullable=False, server_default="0"))
    op.add_column("trade_notifications", sa.Column("event_key", sa.String(32), nullable=False, server_default="once"))
    op.drop_constraint("uq_trade_notifications_event", "trade_notifications", type_="unique")
    op.create_unique_constraint("uq_trade_notifications_event_key", "trade_notifications", ["kind", "request_id", "event", "event_key"])
    op.create_table(
        "trade_messages", sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("request_id", sa.Integer, nullable=False),
        sa.Column("sender_uid", UID, sa.ForeignKey("users.firebase_uid"), nullable=False),
        sa.Column("recipient_uid", UID, sa.ForeignKey("users.firebase_uid"), nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("read_at", sa.DateTime), **OPTIONS,
    )
    op.create_index("ix_trade_messages_thread", "trade_messages", ["kind", "request_id", "id"])


def downgrade():
    raise RuntimeError("Downgrade would lose university, fulfillment or DM data; restore a verified backup.")
