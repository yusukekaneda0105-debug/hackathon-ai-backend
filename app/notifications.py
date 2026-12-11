from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select

from app.models import TradeNotification, utc_now
from app.products import MYSQL_INT_MAX, AuthenticatedUser, ProductID, Session, UTCDateTime

router = APIRouter(prefix="/api/v1/me/notifications", tags=["notifications"])
Kind = Literal["product", "skill"]
Event = Literal["requested", "accepted", "rejected", "cancelled", "completed", "mock_in_transit", "mock_delivered"]


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: Kind
    request_id: int
    event: Event
    created_at: UTCDateTime
    read_at: UTCDateTime | None


class UnreadCount(BaseModel):
    unread_count: int


def notify(
    session: Session, recipient_uid: str, kind: Kind, request_id: int, event: Event
) -> None:
    session.add(TradeNotification(
        recipient_uid=recipient_uid, kind=kind, request_id=request_id, event=event
    ))


@router.get("", response_model=list[NotificationResponse])
async def list_notifications(
    user: AuthenticatedUser, session: Session, unread_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=MYSQL_INT_MAX)] = 0,
):
    statement = (
        select(TradeNotification)
        .where(TradeNotification.recipient_uid == user.uid)
        .order_by(TradeNotification.id.desc())
        .limit(limit)
        .offset(offset)
    )
    if unread_only:
        statement = statement.where(TradeNotification.read_at.is_(None))
    return (await session.scalars(statement)).all()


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
    async with session.begin():
        notification = await session.scalar(
            select(TradeNotification)
            .where(TradeNotification.id == notification_id, TradeNotification.recipient_uid == user.uid)
            .with_for_update()
        )
        if notification is None:
            raise HTTPException(404, "Notification not found")
        if notification.read_at is None:
            notification.read_at = utc_now()
    return notification
