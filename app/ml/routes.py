from math import log1p
from typing import Annotated, Literal

import numpy as np
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.ml.models import (
    CLUSTER_MODEL_VERSION,
    cluster_model,
    listing,
    price_model,
    same_cluster_distances,
)
from app.models import Product
from app.products import MYSQL_INT_MAX, AuthenticatedUser, Condition, ProductResponse, Session
from app.universities import can_view_listing, listing_scope

router = APIRouter(prefix="/api/v1/ml", tags=["machine learning"])
CANDIDATE_LIMIT = 200


class PriceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=120)
    category: str = Field(min_length=1, max_length=60)
    brand: str | None = Field(default=None, max_length=80)
    condition: Condition


class PriceEstimate(BaseModel):
    estimated_price_yen: int
    range_low_yen: int
    range_high_yen: int
    model_version: str
    category_seen: bool


class SimilarProducts(BaseModel):
    product_id: int
    method: Literal["cluster", "category_fallback", "none"]
    model_version: str | None = None
    items: list[ProductResponse]


@router.post("/price-estimate", response_model=PriceEstimate)
def estimate_price(body: PriceInput):
    try:
        model, margin, categories, version = price_model()
    except FileNotFoundError as exc:
        raise HTTPException(503, "Price model training data is unavailable") from exc

    product = listing(body.title, body.category, body.brand, body.condition)
    prediction = model.predict(np.asarray([product], dtype=object))[0]
    estimate = max(1, round(float(prediction)))
    return PriceEstimate(
        estimated_price_yen=estimate,
        range_low_yen=max(1, estimate - margin),
        range_high_yen=estimate + margin,
        model_version=version,
        category_seen=product.category in categories,
    )


def rank_similar(product: Product, candidates: list[Product], limit: int) -> SimilarProducts:
    listings = [
        listing(item.title, item.category, item.brand, item.condition, item.price_yen)
        for item in [product, *candidates]
    ]
    target, *others = listings
    try:
        model, categories = cluster_model()
    except FileNotFoundError:
        model, categories = None, frozenset()

    if model is not None and target.category in categories:
        peers = [
            (distance, candidates[index].id, candidates[index])
            for index, distance in same_cluster_distances(model, target, others).items()
        ]
        if peers:
            matches = [item for _, _, item in sorted(peers)[:limit]]
            return SimilarProducts(
                product_id=product.id,
                method="cluster",
                model_version=CLUSTER_MODEL_VERSION,
                items=matches,
            )

    same_category = [
        item for row, item in zip(others, candidates, strict=True) if row.category == target.category
    ]
    matches = sorted(
        same_category,
        key=lambda item: (abs(log1p(item.price_yen) - log1p(product.price_yen)), item.id),
    )[:limit]
    return SimilarProducts(
        product_id=product.id,
        method="category_fallback" if matches else "none",
        items=matches,
    )


@router.get("/similar-products", response_model=SimilarProducts)
async def similar_products(
    product_id: Annotated[int, Query(gt=0, le=MYSQL_INT_MAX)],
    session: Session, user: AuthenticatedUser,
    limit: Annotated[int, Query(ge=1, le=20)] = 6,
):
    product = await session.get(Product, product_id)
    if product is None or product.withdrawn_at is not None or not can_view_listing(product, user):
        raise HTTPException(404, "Product not found")

    statement = (
        select(Product)
        .where(
            Product.id != product_id,
            Product.status == "available",
            Product.withdrawn_at.is_(None), listing_scope(Product, user),
        )
        .order_by(Product.id.desc())
        .limit(CANDIDATE_LIMIT)
    )
    candidates = list(await session.scalars(statement))
    if not candidates:
        return SimilarProducts(product_id=product_id, method="none", items=[])
    return await run_in_threadpool(rank_similar, product, candidates, limit)
