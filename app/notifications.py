from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, update

from app.models import Product, ProductPurchaseRequest, Skill, SkillRequest, TradeNotification, utc_now
from app.products import MYSQL_INT_MAX, AuthenticatedUser, ProductID, Session, UTCDateTime

router = APIRouter(prefix="/api/v1/me/notifications", tags=["notifications"])
Kind = Literal["product", "skill"]
Event = Literal[
    "requested", "accepted", "rejected", "cancelled", "completed", "mock_in_transit", "mock_delivered",
    "message", "meetup_selected", "meetup_agreed", "paid", "box_deposited", "mock_label_created",
]


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: Kind
    request_id: int
    event: Event
    listing_title: str | None
    created_at: UTCDateTime
    read_at: UTCDateTime | None


class UnreadCount(BaseModel):
    unread_count: int


class MarkedReadCount(BaseModel):
    marked_read_count: int


def notification_details():
    # Soft withdrawal preserves the associated listing and its title.
    return (
        select(
            TradeNotification.id, TradeNotification.kind, TradeNotification.request_id,
            TradeNotification.event, TradeNotification.created_at, TradeNotification.read_at,
            func.coalesce(Product.title, Skill.title).label("listing_title"),
        )
        .select_from(TradeNotification)
        .outerjoin(
            ProductPurchaseRequest,
            (TradeNotification.kind == "product") & (TradeNotification.request_id == ProductPurchaseRequest.id),
        )
        .outerjoin(Product, Product.id == ProductPurchaseRequest.product_id)
        .outerjoin(
            SkillRequest,
            (TradeNotification.kind == "skill") & (TradeNotification.request_id == SkillRequest.id),
        )
        .outerjoin(Skill, Skill.id == SkillRequest.skill_id)
    )


def notify(
    session: Session, recipient_uid: str, kind: Kind, request_id: int, event: Event, key: str = "once"
) -> None:
    session.add(TradeNotification(
        recipient_uid=recipient_uid, kind=kind, request_id=request_id, event=event, event_key=key
    ))


@router.get("", response_model=list[NotificationResponse])
async def list_notifications(
    user: AuthenticatedUser, session: Session, unread_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=MYSQL_INT_MAX)] = 0,
):
    statement = (
        notification_details()
        .where(TradeNotification.recipient_uid == user.uid)
        .order_by(TradeNotification.id.desc())
        .limit(limit)
        .offset(offset)
    )
    if unread_only:
        statement = statement.where(TradeNotification.read_at.is_(None))
    return (await session.execute(statement)).mappings().all()


@router.get("/unread-count", response_model=UnreadCount)
async def unread_count(user: AuthenticatedUser, session: Session) -> UnreadCount:
    count = await session.scalar(
        select(func.count()).select_from(TradeNotification).where(
            TradeNotification.recipient_uid == user.uid, TradeNotification.read_at.is_(None)
        )
    )
    return UnreadCount(unread_count=count)


@router.patch("/{notification_id}/read", response_model=NotificationResponse)
async def mark_read(notification_id: ProductID, user: AuthenticatedUser, session: Session):
    own_notification = (
        TradeNotification.id == notification_id,
        TradeNotification.recipient_uid == user.uid,
    )
    async with session.begin():
        await session.execute(
            update(TradeNotification)
            .where(*own_notification, TradeNotification.read_at.is_(None))
            .values(read_at=utc_now())
        )
        notification = (
            await session.execute(notification_details().where(*own_notification))
        ).mappings().one_or_none()
        if notification is None:
            raise HTTPException(404, "Notification not found")
    return notification


@router.patch("/trades/{kind}/{request_id}/read", response_model=MarkedReadCount)
async def mark_trade_read(
    kind: Kind, request_id: ProductID, user: AuthenticatedUser, session: Session,
) -> MarkedReadCount:
    async with session.begin():
        result = await session.execute(
            update(TradeNotification)
            .where(
                TradeNotification.recipient_uid == user.uid,
                TradeNotification.kind == kind,
                TradeNotification.request_id == request_id,
                TradeNotification.read_at.is_(None),
            )
            .values(read_at=utc_now())
        )
    return MarkedReadCount(marked_read_count=result.rowcount)
