import os
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, true
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import FirebaseUser, require_user
from app.database import get_session
from app.models import MeetupPoint, Product, ProductPurchaseRequest, University, User

router = APIRouter(prefix="/api/v1", tags=["universities"])
MAX_ID = 2_147_483_647
Session = Annotated[AsyncSession, Depends(get_session)]
SignedIn = Annotated[FirebaseUser, Depends(require_user)]



def is_developer(user: FirebaseUser) -> bool:
    configured = os.getenv("DEVELOPER_EMAILS", "")
    allowed = {email.strip().lower() for email in configured.split(",") if email.strip()}
    return 0 < len(allowed) <= 2 and (user.email or "").strip().lower() in allowed


@dataclass(frozen=True)
class CampusActor(FirebaseUser):
    university_id: int | None = None
    developer: bool = False


async def get_campus_actor(user: SignedIn) -> CampusActor:
    dev = is_developer(user)
    async with asynccontextmanager(get_session)() as session:
        chosen = await session.scalar(select(User.university_id).where(User.firebase_uid == user.uid))
    if not dev and chosen is None:
        raise HTTPException(403, "Select a university first")
    return CampusActor(user.uid, user.email, user.display_name, user.email_verified, chosen, dev)


CampusUser = Annotated[CampusActor, Depends(get_campus_actor)]


def listing_scope(model, user: CampusActor):
    if user.developer:
        return true()
    return model.is_global.is_(True) | (model.university_id == user.university_id)


def can_view_listing(listing, user: CampusActor) -> bool:
    return user.developer or listing.is_global or listing.university_id == user.university_id


async def can_request_listing(session: AsyncSession, listing, user: CampusActor) -> bool:
    if not can_view_listing(listing, user):
        return False
    if user.developer or listing.is_global:
        return True
    seller_university = await session.scalar(
        select(User.university_id).where(User.firebase_uid == listing.seller_uid)
    )
    return seller_university == user.university_id


async def ensure_user(session: AsyncSession, user: FirebaseUser) -> None:
    statement = insert(User).values(
        firebase_uid=user.uid, email=user.email, display_name=user.display_name
    )
    await session.execute(statement.on_duplicate_key_update(firebase_uid=User.firebase_uid))


class UniversityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str


class PointResponse(UniversityResponse):
    university_id: int


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    university_id: int = Field(strict=True, gt=0, le=MAX_ID)


class UniversityProfile(BaseModel):
    university_id: int | None
    is_developer: bool
    selection_required: bool


@router.get("/universities", response_model=list[UniversityResponse])
async def list_universities(session: Session):
    return (await session.scalars(select(University).order_by(University.id))).all()


@router.get("/me/university")
async def my_university(user: SignedIn, session: Session) -> UniversityProfile:
    chosen = await session.scalar(select(User.university_id).where(User.firebase_uid == user.uid))
    dev = is_developer(user)
    return UniversityProfile(university_id=chosen, is_developer=dev, selection_required=chosen is None and not dev)


@router.put("/me/university")
async def select_university(body: Selection, user: SignedIn, session: Session) -> UniversityProfile:
    async with session.begin():
        if await session.get(University, body.university_id) is None:
            raise HTTPException(404, "University not found")
        await ensure_user(session, user)
        account = await session.get_one(User, user.uid, with_for_update=True)
        if account.university_id is not None and account.university_id != body.university_id:
            raise HTTPException(409, "University already selected")
        account.university_id = body.university_id
    return UniversityProfile(university_id=body.university_id, is_developer=is_developer(user), selection_required=False)


@router.get("/universities/{university_id}/meetup-points", response_model=list[PointResponse])
async def list_points(
    university_id: Annotated[int, Path(gt=0, le=MAX_ID)], user: CampusUser, session: Session,
    request_id: Annotated[int | None, Query(gt=0, le=MAX_ID)] = None,
):
    if request_id is not None:
        permitted = await session.scalar(
            select(ProductPurchaseRequest.id).join(Product)
            .where(
                ProductPurchaseRequest.id == request_id,
                Product.university_id == university_id,
                ProductPurchaseRequest.selected_method == "campus_meetup",
                (ProductPurchaseRequest.buyer_uid == user.uid) | (Product.seller_uid == user.uid),
            )
        )
        if permitted is None:
            raise HTTPException(404, "University not found")
    elif not user.developer and university_id != user.university_id:
        raise HTTPException(404, "University not found")
    if await session.get(University, university_id) is None:
        raise HTTPException(404, "University not found")
    stmt = select(MeetupPoint).where(MeetupPoint.university_id == university_id).order_by(MeetupPoint.id)
    return (await session.scalars(stmt)).all()
