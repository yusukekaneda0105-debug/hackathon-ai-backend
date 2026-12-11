from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, HttpUrl, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import FirebaseUser, require_user
from app.database import get_session
from app.models import Product, ProductPurchaseRequest, User
from app.shipping import DEFAULT_DELIVERY_METHOD, DeliveryMethod

router = APIRouter(prefix="/api/v1/products", tags=["products"])

MYSQL_INT_MAX = 2_147_483_647
ProductID = Annotated[int, Path(gt=0, le=MYSQL_INT_MAX)]
Session = Annotated[AsyncSession, Depends(get_session)]
AuthenticatedUser = Annotated[FirebaseUser, Depends(require_user)]
Condition = Literal["like_new", "good", "fair"]
UTCDateTime = Annotated[datetime, AfterValidator(lambda value: value.replace(tzinfo=UTC))]
Title = Annotated[str, Field(min_length=1, max_length=120)]
Description = Annotated[str, Field(min_length=1, max_length=4000)]
Category = Annotated[str, Field(min_length=1, max_length=60)]
Price = Annotated[int, Field(strict=True, gt=0, le=MYSQL_INT_MAX)]


def unique_delivery_methods(methods: list[DeliveryMethod]) -> list[DeliveryMethod]:
    if len(set(methods)) != len(methods):
        raise ValueError("Delivery methods must be unique")
    return methods


DeliveryMethods = Annotated[
    list[DeliveryMethod], Field(min_length=1, max_length=3), AfterValidator(unique_delivery_methods)
]


class ProductCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: Title
    description: Description
    category: Category
    brand: str | None = Field(default=None, max_length=80)
    condition: Condition
    price_yen: Price
    image_url: HttpUrl | None = None
    delivery_methods: DeliveryMethods = Field(default_factory=lambda: [DEFAULT_DELIVERY_METHOD])


class ProductUpdate(ProductCreate):
    title: Title | None = None
    description: Description | None = None
    category: Category | None = None
    condition: Condition | None = None
    price_yen: Price | None = None
    delivery_methods: DeliveryMethods | None = None

    @model_validator(mode="after")
    def check_updates(self):
        updates = self.model_dump(exclude_unset=True)
        if not updates:
            raise ValueError("Provide at least one field to edit")
        for field in ("title", "description", "category", "condition", "price_yen", "delivery_methods"):
            if field in updates and updates[field] is None:
                raise ValueError(f"{field} cannot be null")
        return self


class ProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    seller_uid: str
    title: str
    description: str
    category: str
    brand: str | None
    condition: Condition
    price_yen: int
    image_url: str | None
    delivery_methods: DeliveryMethods
    status: Literal["available", "sold"]
    created_at: UTCDateTime
    updated_at: UTCDateTime


async def ensure_user(session: AsyncSession, user: FirebaseUser) -> None:
    statement = insert(User).values(
        firebase_uid=user.uid, email=user.email, display_name=user.display_name
    )
    # Preserve the existing row when the same Firebase user writes concurrently.
    await session.execute(statement.on_duplicate_key_update(firebase_uid=User.firebase_uid))


async def pending_purchase_request(session: AsyncSession, product_id: int) -> int | None:
    # Callers hold the product row lock before checking or changing a pending request.
    return await session.scalar(
        select(ProductPurchaseRequest.id)
        .where(ProductPurchaseRequest.pending_product_id == product_id)
    )


@router.get("", response_model=list[ProductResponse])
async def list_products(
    session: Session,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=MYSQL_INT_MAX)] = 0,
):
    statement = (
        select(Product)
        .where(Product.withdrawn_at.is_(None))
        .order_by(Product.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return (await session.scalars(statement)).all()


@router.get("/{product_id}", response_model=ProductResponse)
async def get_product(product_id: ProductID, session: Session):
    product = await session.get(Product, product_id)
    if product is None or product.withdrawn_at is not None:
        raise HTTPException(404, "Product not found")
    return product


@router.post("", response_model=ProductResponse, status_code=201)
async def create_product(body: ProductCreate, user: AuthenticatedUser, session: Session):
    product = Product(seller_uid=user.uid, **body.model_dump(mode="json"))
    async with session.begin():
        await ensure_user(session, user)
        session.add(product)
    return product


@router.patch("/{product_id}", response_model=ProductResponse)
async def update_product(
    product_id: ProductID, body: ProductUpdate, user: AuthenticatedUser, session: Session
):
    async with session.begin():
        product = await session.get(Product, product_id, with_for_update=True)
        if product is None:
            raise HTTPException(404, "Product not found")
        if product.withdrawn_at is not None:
            raise HTTPException(404, "Product not found")
        if product.seller_uid != user.uid:
            raise HTTPException(403, "Only the seller can edit this product")
        if product.status == "sold":
            raise HTTPException(409, "Product is already sold")
        if await pending_purchase_request(session, product.id) is not None:
            raise HTTPException(409, "Product has a pending purchase request")

        for field, value in body.model_dump(mode="json", exclude_unset=True).items():
            setattr(product, field, value)
    return product


@router.post("/{product_id}/withdraw", status_code=204)
async def withdraw_product(
    product_id: ProductID, user: AuthenticatedUser, session: Session
) -> None:
    async with session.begin():
        product = await session.get(Product, product_id, with_for_update=True)
        if product is None or product.withdrawn_at is not None:
            raise HTTPException(404, "Product not found")
        if product.seller_uid != user.uid:
            raise HTTPException(403, "Only the seller can withdraw this product")
        if product.status == "sold":
            raise HTTPException(409, "Product is already sold")
        if await pending_purchase_request(session, product.id) is not None:
            raise HTTPException(409, "Product has a pending purchase request")
        product.withdrawn_at = datetime.now(UTC).replace(tzinfo=None, microsecond=0)


@router.post("/{product_id}/purchase", deprecated=True, responses={409: {"description": "Purchase request required"}})
async def purchase_product(product_id: ProductID, user: AuthenticatedUser) -> None:
    # Keep a clear migration error for clients that still call the direct-purchase route.
    raise HTTPException(409, "Direct purchase is disabled; create a purchase request")
