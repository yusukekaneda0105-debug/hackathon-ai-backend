from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.models import Product, Purchase, Skill, SkillRequest
from app.products import MYSQL_INT_MAX, AuthenticatedUser, ProductResponse, Session, UTCDateTime
from app.skills import ACTIVE_REQUEST_STATUSES, SkillImagePath, SkillSummary

router = APIRouter(prefix="/api/v1/me", tags=["account"])


class Pagination(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=MYSQL_INT_MAX)


class PurchasedProduct(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    image_url: str | None


class PurchaseHistoryItem(BaseModel):
    id: int
    product_id: int
    price_yen: int
    purchased_at: UTCDateTime
    status: Literal["purchased"] = "purchased"
    product: PurchasedProduct


class MySkillResponse(SkillSummary):
    image_path: SkillImagePath | None
    created_at: UTCDateTime
    status: Literal["active"] = "active"
    has_active_requests: bool


@router.get("/products", response_model=list[ProductResponse])
async def list_my_products(
    user: AuthenticatedUser, session: Session, page: Annotated[Pagination, Query()]
):
    statement = (
        select(Product)
        .where(Product.seller_uid == user.uid, Product.withdrawn_at.is_(None))
        .order_by(Product.id.desc())
        .limit(page.limit)
        .offset(page.offset)
    )
    return (await session.scalars(statement)).all()


@router.get("/purchases", response_model=list[PurchaseHistoryItem])
async def list_my_purchases(
    user: AuthenticatedUser, session: Session, page: Annotated[Pagination, Query()]
):
    statement = (
        select(Purchase, Product)
        .join(Product, Product.id == Purchase.product_id)
        .where(Purchase.buyer_uid == user.uid)
        .order_by(Purchase.purchased_at.desc(), Purchase.id.desc())
        .limit(page.limit)
        .offset(page.offset)
    )
    return [
        PurchaseHistoryItem(
            id=purchase.id,
            product_id=purchase.product_id,
            price_yen=purchase.price_yen,
            purchased_at=purchase.purchased_at,
            product=PurchasedProduct.model_validate(product),
        )
        for purchase, product in await session.execute(statement)
    ]


@router.get("/skills", response_model=list[MySkillResponse])
async def list_my_skills(
    user: AuthenticatedUser, session: Session, page: Annotated[Pagination, Query()]
):
    has_active_requests = (
        select(SkillRequest.id)
        .where(SkillRequest.skill_id == Skill.id, SkillRequest.status.in_(ACTIVE_REQUEST_STATUSES))
        .exists()
    )
    statement = (
        select(
            Skill.id,
            Skill.title,
            Skill.image_path,
            Skill.price_type,
            Skill.price_yen,
            Skill.created_at,
            has_active_requests.label("has_active_requests"),
        )
        .where(Skill.seller_uid == user.uid, Skill.withdrawn_at.is_(None))
        .order_by(Skill.created_at.desc(), Skill.id.desc())
        .limit(page.limit)
        .offset(page.offset)
    )
    return (await session.execute(statement)).mappings().all()
