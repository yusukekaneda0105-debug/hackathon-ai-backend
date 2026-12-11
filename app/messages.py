from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update

from app.models import Product, ProductPurchaseRequest, Skill, SkillRequest, TradeMessage, User, utc_now
from app.notifications import Kind, MarkedReadCount, UnreadCount, notify
from app.products import MYSQL_INT_MAX, AuthenticatedUser, ProductID, Session, UTCDateTime
from app.universities import CampusActor

router = APIRouter(prefix="/api/v1/trades/{kind}/{request_id}/messages", tags=["trade messages"])


class SendMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    body: str = Field(min_length=1, max_length=2000)


class ReadMessages(BaseModel):
    model_config = ConfigDict(extra="forbid")
    through_id: int = Field(strict=True, gt=0, le=MYSQL_INT_MAX)


class MessageResponse(BaseModel):
    id: int
    body: str
    is_mine: bool
    created_at: UTCDateTime
    read_at: UTCDateTime | None


async def require_peer(session: Session, kind: Kind, request_id: int, user: CampusActor) -> str:
    if kind == "product":
        trade, listing, buyer_uid = ProductPurchaseRequest, Product, ProductPurchaseRequest.buyer_uid
    else:
        trade, listing, buyer_uid = SkillRequest, Skill, SkillRequest.requester_uid
    stmt = select(buyer_uid, listing.seller_uid, trade.cross_campus_allowed, listing.is_global)
    row = (await session.execute(stmt.join_from(trade, listing).where(trade.id == request_id))).one_or_none()
    if row is None or user.uid not in {row[0], row[1]}:
        raise HTTPException(404, "Trade conversation not found")
    buyer, seller, cross_campus, global_listing = row
    peer = seller if user.uid == buyer else buyer
    if not (user.developer or cross_campus or global_listing):
        peer_university = await session.scalar(select(User.university_id).where(User.firebase_uid == peer))
        if user.university_id != peer_university:
            raise HTTPException(404, "Trade conversation not found")
    return peer


def message_data(message: TradeMessage, uid: str) -> MessageResponse:
    return MessageResponse(
        id=message.id, body=message.body, is_mine=message.sender_uid == uid,
        created_at=message.created_at, read_at=message.read_at,
    )


@router.get("", response_model=list[MessageResponse])
async def list_messages(
    kind: Kind, request_id: ProductID, user: AuthenticatedUser, session: Session,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    before_id: Annotated[int | None, Query(gt=0, le=MYSQL_INT_MAX)] = None,
):
    await require_peer(session, kind, request_id, user)
    stmt = select(TradeMessage).where(
        TradeMessage.kind == kind, TradeMessage.request_id == request_id
    ).order_by(TradeMessage.id.desc()).limit(limit)
    if before_id is not None:
        stmt = stmt.where(TradeMessage.id < before_id)
    return [message_data(message, user.uid) for message in await session.scalars(stmt)]


@router.post("", response_model=MessageResponse, status_code=201)
async def send_message(kind: Kind, request_id: ProductID, body: SendMessage, user: AuthenticatedUser, session: Session):
    async with session.begin():
        peer = await require_peer(session, kind, request_id, user)
        message = TradeMessage(kind=kind, request_id=request_id, sender_uid=user.uid, recipient_uid=peer, body=body.body)
        session.add(message)
        await session.flush()
        notify(session, peer, kind, request_id, "message", str(message.id))
    return message_data(message, user.uid)


@router.get("/unread-count")
async def unread_messages(kind: Kind, request_id: ProductID, user: AuthenticatedUser, session: Session) -> UnreadCount:
    await require_peer(session, kind, request_id, user)
    count = await session.scalar(select(func.count()).select_from(TradeMessage).where(
        TradeMessage.kind == kind, TradeMessage.request_id == request_id,
        TradeMessage.recipient_uid == user.uid, TradeMessage.read_at.is_(None),
    ))
    return UnreadCount(unread_count=count)


@router.patch("/read")
async def mark_messages_read(
    kind: Kind, request_id: ProductID, body: ReadMessages, user: AuthenticatedUser, session: Session,
) -> MarkedReadCount:
    async with session.begin():
        await require_peer(session, kind, request_id, user)
        result = await session.execute(update(TradeMessage).where(
            TradeMessage.kind == kind, TradeMessage.request_id == request_id,
            TradeMessage.recipient_uid == user.uid, TradeMessage.read_at.is_(None),
            TradeMessage.id <= body.through_id,
        ).values(read_at=utc_now()))
    return MarkedReadCount(marked_read_count=result.rowcount)
