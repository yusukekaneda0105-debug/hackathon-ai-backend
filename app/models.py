from datetime import UTC, datetime

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Computed, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utc_now() -> datetime:
    # MySQL DATETIME stores a wall-clock value. All application writes use UTC.
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


class Base(DeclarativeBase):
    pass


class University(Base):
    __tablename__ = "universities"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))


class MeetupPoint(Base):
    __tablename__ = "meetup_points"
    id: Mapped[int] = mapped_column(primary_key=True)
    university_id: Mapped[int] = mapped_column(ForeignKey("universities.id"))
    name: Mapped[str] = mapped_column(String(100))


class User(Base):
    __tablename__ = "users"
    __table_args__ = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}

    firebase_uid: Mapped[str] = mapped_column(
        String(128, collation="utf8mb4_0900_bin"), primary_key=True
    )
    email: Mapped[str | None] = mapped_column(String(320))
    display_name: Mapped[str | None] = mapped_column(String(255))
    university_id: Mapped[int | None] = mapped_column(ForeignKey("universities.id"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("`condition` IN ('like_new', 'good', 'fair')", name="ck_products_condition"),
        CheckConstraint("status IN ('available', 'sold')", name="ck_products_status"),
        CheckConstraint("price_yen > 0", name="ck_products_price"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    seller_uid: Mapped[str] = mapped_column(
        String(128, collation="utf8mb4_0900_bin"), ForeignKey("users.firebase_uid")
    )
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    hazard_warning_code: Mapped[str | None] = mapped_column(String(32))
    category: Mapped[str] = mapped_column(String(60))
    brand: Mapped[str | None] = mapped_column(String(80))
    condition: Mapped[str] = mapped_column(String(8))
    price_yen: Mapped[int]
    image_url: Mapped[str | None] = mapped_column(String(2083))
    status: Mapped[str] = mapped_column(String(9), default="available")
    delivery_methods: Mapped[list[str]] = mapped_column(
        JSON(), server_default=text("(JSON_ARRAY('campus_meetup'))")
    )
    university_id: Mapped[int | None] = mapped_column(ForeignKey("universities.id"))
    is_global: Mapped[bool] = mapped_column(Boolean(), server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)


class Purchase(Base):
    __tablename__ = "purchases"
    __table_args__ = (
        UniqueConstraint("product_id", name="uq_purchases_product_id"),
        CheckConstraint("price_yen > 0", name="ck_purchases_price"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    buyer_uid: Mapped[str] = mapped_column(
        String(128, collation="utf8mb4_0900_bin"), ForeignKey("users.firebase_uid")
    )
    purchased_at: Mapped[datetime] = mapped_column(default=utc_now)
    price_yen: Mapped[int]


class ProductPurchaseRequest(Base):
    __tablename__ = "product_purchase_requests"
    __table_args__ = (
        UniqueConstraint("pending_product_id", name="uq_product_purchase_requests_pending"),
        UniqueConstraint("purchase_id", name="uq_product_purchase_requests_purchase"),
        CheckConstraint(
            "status IN ('pending', 'purchased', 'rejected', 'cancelled')",
            name="ck_product_purchase_requests_status",
        ),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    buyer_uid: Mapped[str] = mapped_column(
        String(128, collation="utf8mb4_0900_bin"), ForeignKey("users.firebase_uid")
    )
    purchase_id: Mapped[int | None] = mapped_column(ForeignKey("purchases.id"))
    price_yen: Mapped[int]
    requested_methods: Mapped[list[str]] = mapped_column(JSON())
    selected_method: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(9), default="pending")
    pending_product_id: Mapped[int | None] = mapped_column(
        Integer, Computed("CASE WHEN status = 'pending' THEN product_id ELSE NULL END", persisted=True)
    )
    shipping_destination: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    shipping_parcel: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    shipping_quote: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    shipping_status: Mapped[str | None] = mapped_column(String(24))
    mock_tracking_number: Mapped[str | None] = mapped_column(String(32))
    settlement: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime())
    cross_campus_allowed: Mapped[bool] = mapped_column(Boolean(), server_default=text("0"))

    approved_at: Mapped[datetime | None]
    paid_at: Mapped[datetime | None]
    box_deposited_at: Mapped[datetime | None]
    buyer_meetup: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    seller_meetup: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    meetup_revision: Mapped[int] = mapped_column(server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class Skill(Base):
    __tablename__ = "skills"
    __table_args__ = (
        CheckConstraint("price_type IN ('fixed', 'hourly', 'quote')", name="ck_skills_price_type"),
        CheckConstraint(
            "(price_yen IS NULL AND price_type = 'quote') OR price_yen > 0 AND price_yen IS NOT NULL",
            name="ck_skills_price",
        ),
        CheckConstraint("delivery_mode IN ('online', 'on_campus', 'both')", name="ck_skills_delivery"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    seller_uid: Mapped[str] = mapped_column(
        String(128, collation="utf8mb4_0900_bin"), ForeignKey("users.firebase_uid")
    )
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(60))
    price_type: Mapped[str] = mapped_column(String(6))
    price_yen: Mapped[int | None]
    delivery_mode: Mapped[str] = mapped_column(String(9))
    duration_minutes: Mapped[int | None]
    image_path: Mapped[str | None] = mapped_column(String(255))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
    university_id: Mapped[int | None] = mapped_column(ForeignKey("universities.id"))
    is_global: Mapped[bool] = mapped_column(Boolean(), server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class SkillRequest(Base):
    __tablename__ = "skill_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('requested', 'accepted', 'declined', 'completed', 'cancelled')",
            name="ck_skill_requests_status",
        ),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    skill_id: Mapped[int] = mapped_column(ForeignKey("skills.id"))
    requester_uid: Mapped[str] = mapped_column(
        String(128, collation="utf8mb4_0900_bin"), ForeignKey("users.firebase_uid")
    )
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(9), default="requested")
    skill_snapshot: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    cross_campus_allowed: Mapped[bool] = mapped_column(Boolean(), server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class ProductFavorite(Base):
    __tablename__ = "product_favorites"
    __table_args__ = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}

    user_uid: Mapped[str] = mapped_column(
        String(128, collation="utf8mb4_0900_bin"), ForeignKey("users.firebase_uid"), primary_key=True
    )
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class SkillFavorite(Base):
    __tablename__ = "skill_favorites"
    __table_args__ = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}

    user_uid: Mapped[str] = mapped_column(
        String(128, collation="utf8mb4_0900_bin"), ForeignKey("users.firebase_uid"), primary_key=True
    )
    skill_id: Mapped[int] = mapped_column(ForeignKey("skills.id"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class TradeNotification(Base):
    __tablename__ = "trade_notifications"
    __table_args__ = (
        UniqueConstraint("kind", "request_id", "event", "event_key", name="uq_trade_notifications_event_key"),
        Index("ix_trade_notifications_recipient_unread", "recipient_uid", "read_at"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    recipient_uid: Mapped[str] = mapped_column(
        String(128, collation="utf8mb4_0900_bin"), ForeignKey("users.firebase_uid")
    )
    kind: Mapped[str] = mapped_column(String(8))
    request_id: Mapped[int]
    event: Mapped[str] = mapped_column(String(24))
    event_key: Mapped[str] = mapped_column(String(32), server_default="once")
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    read_at: Mapped[datetime | None] = mapped_column(DateTime())

class TradeMessage(Base):
    __tablename__ = "trade_messages"
    __table_args__ = (
        Index("ix_trade_messages_thread", "kind", "request_id", "id"),
        {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"},
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(8))
    request_id: Mapped[int]
    sender_uid: Mapped[str] = mapped_column(
        String(128, collation="utf8mb4_0900_bin"), ForeignKey("users.firebase_uid")
    )
    recipient_uid: Mapped[str] = mapped_column(
        String(128, collation="utf8mb4_0900_bin"), ForeignKey("users.firebase_uid")
    )
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    read_at: Mapped[datetime | None]
