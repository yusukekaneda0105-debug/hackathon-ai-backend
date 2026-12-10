from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import delete, select
from sqlalchemy.dialects.mysql import insert

from app.models import Product, ProductFavorite
from app.products import (
    MYSQL_INT_MAX,
    AuthenticatedUser,
    ProductID,
    ProductResponse,
    Session,
    ensure_user,
)

router = APIRouter(prefix="/api/v1", tags=["favorites"])


@router.get("/me/favorites", response_model=list[ProductResponse])
async def list_favorites(
    user: AuthenticatedUser,
    session: Session,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=MYSQL_INT_MAX)] = 0,
):
    statement = (
        select(Product)
        .join(ProductFavorite)
        .where(ProductFavorite.user_uid == user.uid, Product.withdrawn_at.is_(None))
        .order_by(ProductFavorite.created_at.desc(), ProductFavorite.product_id.desc())
        .limit(limit)
        .offset(offset)
    )
    return (await session.scalars(statement)).all()


@router.put("/products/{product_id}/favorite", status_code=204)
async def add_favorite(product_id: ProductID, user: AuthenticatedUser, session: Session):
    async with session.begin():
        product = await session.get(Product, product_id)
        if product is None or product.withdrawn_at is not None:
            raise HTTPException(404, "Product not found")
        await ensure_user(session, user)
        statement = insert(ProductFavorite).values(user_uid=user.uid, product_id=product_id)
        await session.execute(statement.on_duplicate_key_update(product_id=ProductFavorite.product_id))


@router.delete("/products/{product_id}/favorite", status_code=204)
async def remove_favorite(product_id: ProductID, user: AuthenticatedUser, session: Session):
    async with session.begin():
        await session.execute(
            delete(ProductFavorite).where(
                ProductFavorite.user_uid == user.uid,
                ProductFavorite.product_id == product_id,
            )
        )
