from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import select

from app.account import Pagination, PurchasedProduct
from app.models import Product, ProductPurchaseRequest, Purchase, utc_now
from app.notifications import notify
from app.products import (
    AuthenticatedUser, DeliveryMethods, ProductID, Session, UTCDateTime, ensure_user,
    pending_purchase_request,
)
from app.shipping import (
    DEMO_PARCEL, DeliveryMethod, Destination, MockShippingStatus, Parcel, ShippingProvider, ShippingQuote,
    ShippingUnavailable, get_shipping_provider,
)

router = APIRouter(prefix="/api/v1", tags=["purchase requests"])
Provider = Annotated[ShippingProvider, Depends(get_shipping_provider)]
TradeStatus = Literal["pending", "purchased", "rejected", "cancelled"]
Role = Literal["buyer", "seller"]
FulfillmentStatus = Literal[
    "awaiting_campus_meetup", "awaiting_campus_box", "awaiting_shipping", "completed"
]
APPROVED_NEXT_STEP = {
    "campus_meetup": "awaiting_campus_meetup",
    "campus_box": "awaiting_campus_box",
    "shipping": "awaiting_shipping",
}
NEXT_SHIPPING_STATUS = {
    "mock_label_created": "mock_in_transit",
    "mock_in_transit": "mock_delivered",
}


class CreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requested_methods: DeliveryMethods
    shipping_destination: Destination | None = None

    @model_validator(mode="after")
    def check_shipping(self):
        if ("shipping" in self.requested_methods) != (self.shipping_destination is not None):
            raise ValueError("Provide shipping_destination only when requesting shipping")
        return self


class UpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["approve", "reject", "cancel"]
    selected_method: DeliveryMethod | None = None

    @model_validator(mode="after")
    def check_method(self):
        if (self.action == "approve") != (self.selected_method is not None):
            raise ValueError("Provide selected_method only when approving")
        return self


class UpdateShipping(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["mock_in_transit", "mock_delivered"]


class TradePage(Pagination):
    role: Role
    active_only: bool = False
    completed_only: bool = False


class Fees(BaseModel):
    method: DeliveryMethod
    sales_fee_yen: int
    buyer_delivery_fee_yen: int
    buyer_total_yen: int
    seller_box_fee_yen: int
    seller_shipping_cost_yen: int
    seller_proceeds_yen: int


class TradeResponse(BaseModel):
    id: int
    product_id: int
    product: PurchasedProduct
    buyer_uid: str
    seller_uid: str
    status: TradeStatus
    requested_methods: DeliveryMethods
    selected_method: DeliveryMethod | None
    purchase_id: int | None
    price_yen: int
    simulation: Literal[True] = True
    settlement_status: Literal["estimated", "mock_settled", "none"]
    estimates: list[Fees]
    settlement: Fees | None
    shipping_destination: Destination | None
    quoted_shipping_yen: int | None
    confirmed_shipping_yen: int | None
    mock_tracking_number: str | None
    shipping_status: MockShippingStatus | None
    fulfillment_status: FulfillmentStatus | None
    completed_at: UTCDateTime | None
    created_at: UTCDateTime
    updated_at: UTCDateTime


def fees(method: DeliveryMethod, price: int, shipping_cost: int = 0) -> Fees:
    sales_fee = price // 10
    box_fee = 100 if method == "campus_box" else 0
    buyer_delivery_fee = 200 if method == "shipping" else box_fee
    return Fees(
        method=method, sales_fee_yen=sales_fee, buyer_delivery_fee_yen=buyer_delivery_fee,
        buyer_total_yen=price + buyer_delivery_fee, seller_box_fee_yen=box_fee,
        seller_shipping_cost_yen=shipping_cost,
        seller_proceeds_yen=price - sales_fee - box_fee - shipping_cost,
    )


def describe_trade(trade: ProductPurchaseRequest, product: Product) -> TradeResponse:
    estimated_shipping = trade.shipping_quote["estimated_yen"] if trade.shipping_quote else None
    estimates = []
    if trade.status == "pending":
        estimates = [
            fees(method, trade.price_yen, (estimated_shipping or 0) if method == "shipping" else 0)
            for method in trade.requested_methods
        ]
    settled = Fees.model_validate(trade.settlement) if trade.settlement is not None else None
    fulfillment = APPROVED_NEXT_STEP.get(trade.selected_method)
    if trade.completed_at is not None or trade.shipping_status == "mock_delivered":
        fulfillment = "completed"
    settlement_status = {"pending": "estimated", "purchased": "mock_settled"}
    return TradeResponse(
        id=trade.id, product_id=product.id, product=PurchasedProduct.model_validate(product),
        buyer_uid=trade.buyer_uid, seller_uid=product.seller_uid, status=trade.status,
        requested_methods=trade.requested_methods, selected_method=trade.selected_method,
        purchase_id=trade.purchase_id, price_yen=trade.price_yen,
        settlement_status=settlement_status.get(trade.status, "none"),
        estimates=estimates, settlement=settled, shipping_destination=trade.shipping_destination,
        quoted_shipping_yen=estimated_shipping,
        confirmed_shipping_yen=(
            settled.seller_shipping_cost_yen if settled and trade.selected_method == "shipping" else None
        ),
        mock_tracking_number=trade.mock_tracking_number, shipping_status=trade.shipping_status,
        fulfillment_status=fulfillment, completed_at=trade.completed_at,
        created_at=trade.created_at, updated_at=trade.updated_at,
    )


@router.post(
    "/products/{product_id}/purchase-requests", response_model=TradeResponse, status_code=201
)
async def create_purchase_request(
    product_id: ProductID, body: CreateRequest, user: AuthenticatedUser, session: Session,
    provider: Provider,
):
    async with session.begin():
        product = await session.get(Product, product_id, with_for_update=True)
        if product is None or product.withdrawn_at is not None:
            raise HTTPException(404, "Product not found")
        if product.seller_uid == user.uid:
            raise HTTPException(403, "You cannot request your own product")
        if product.status != "available":
            raise HTTPException(409, "Product is already sold")
        if not set(body.requested_methods).issubset(product.delivery_methods):
            raise HTTPException(422, "Requested methods are not offered by this product")
        if await pending_purchase_request(session, product.id) is not None:
            raise HTTPException(409, "Product has a pending purchase request")

        quote = None
        if body.shipping_destination is not None:
            try:
                quote = asdict(provider.quote(body.shipping_destination, DEMO_PARCEL))
            except ShippingUnavailable as exc:
                raise HTTPException(503, "Mock shipping provider unavailable") from exc
        await ensure_user(session, user)
        trade = ProductPurchaseRequest(
            product_id=product.id, buyer_uid=user.uid, price_yen=product.price_yen,
            shipping_quote=quote, **body.model_dump(),
        )
        session.add(trade)
        await session.flush()
        notify(session, product.seller_uid, "product", trade.id, "requested")
    return describe_trade(trade, product)


@router.get("/me/purchase-requests", response_model=list[TradeResponse])
async def list_my_purchase_requests(
    user: AuthenticatedUser, session: Session, page: Annotated[TradePage, Query()],
):
    if page.active_only and page.completed_only:
        raise HTTPException(422, "Choose either active_only or completed_only")
    participant = ProductPurchaseRequest.buyer_uid if page.role == "buyer" else Product.seller_uid
    statement = (
        select(ProductPurchaseRequest, Product)
        .join(Product, Product.id == ProductPurchaseRequest.product_id)
        .where(participant == user.uid)
        .order_by(ProductPurchaseRequest.id.desc())
        .limit(page.limit)
        .offset(page.offset)
    )
    if page.active_only:
        awaiting_fulfillment = (
            (ProductPurchaseRequest.status == "purchased")
            & ProductPurchaseRequest.completed_at.is_(None)
            & ProductPurchaseRequest.shipping_status.is_distinct_from("mock_delivered")
        )
        statement = statement.where((ProductPurchaseRequest.status == "pending") | awaiting_fulfillment)
    if page.completed_only:
        statement = statement.where(
            ProductPurchaseRequest.completed_at.is_not(None)
            | (ProductPurchaseRequest.shipping_status == "mock_delivered")
        )
    return [describe_trade(trade, product) for trade, product in await session.execute(statement)]


@router.get("/purchase-requests/{request_id}", response_model=TradeResponse)
async def get_purchase_request(request_id: ProductID, user: AuthenticatedUser, session: Session):
    statement = (
        select(ProductPurchaseRequest, Product).join(Product)
        .where(
            ProductPurchaseRequest.id == request_id,
            (ProductPurchaseRequest.buyer_uid == user.uid) | (Product.seller_uid == user.uid),
        )
    )
    row = (await session.execute(statement)).one_or_none()
    if row is None:
        raise HTTPException(404, "Purchase request not found")
    return describe_trade(*row)


async def lock_trade(
    session: Session, request_id: int, uid: str
) -> tuple[ProductPurchaseRequest, Product]:
    # Use the same lock order as create/edit/withdraw: product first, then request.
    product_id = await session.scalar(
        select(ProductPurchaseRequest.product_id).where(ProductPurchaseRequest.id == request_id)
    )
    if product_id is None:
        raise HTTPException(404, "Purchase request not found")
    product = await session.get_one(Product, product_id, with_for_update=True)
    trade = await session.get_one(ProductPurchaseRequest, request_id, with_for_update=True)
    if uid not in {trade.buyer_uid, product.seller_uid}:
        raise HTTPException(404, "Purchase request not found")
    return trade, product


def clear_shipping_details(trade: ProductPurchaseRequest) -> None:
    trade.shipping_destination = None
    trade.shipping_parcel = None


async def approve_trade(
    trade: ProductPurchaseRequest, product: Product, method: DeliveryMethod | None,
    session: Session, provider: ShippingProvider,
) -> None:
    if method is None or method not in trade.requested_methods:
        raise HTTPException(422, "Select one of the buyer's requested methods")
    if product.withdrawn_at is not None or product.status != "available":
        raise HTTPException(409, "Product is no longer available")

    shipping_cost = 0
    if method == "shipping":
        try:
            shipment = provider.arrange(
                trade.id, Destination.model_validate(trade.shipping_destination),
                Parcel.model_validate(trade.shipping_parcel) if trade.shipping_parcel else DEMO_PARCEL,
                ShippingQuote(**trade.shipping_quote),
            )
        except ShippingUnavailable as exc:
            raise HTTPException(503, "Mock shipping provider unavailable") from exc
        trade.mock_tracking_number = shipment.tracking_number
        trade.shipping_status = shipment.status
        shipping_cost = shipment.confirmed_yen
    else:
        clear_shipping_details(trade)

    purchase = Purchase(product_id=product.id, buyer_uid=trade.buyer_uid, price_yen=trade.price_yen)
    session.add(purchase)
    await session.flush()
    trade.purchase_id = purchase.id
    trade.selected_method = method
    trade.settlement = fees(method, trade.price_yen, shipping_cost).model_dump()
    trade.status = "purchased"
    product.status = "sold"


@router.patch("/purchase-requests/{request_id}", response_model=TradeResponse)
async def update_purchase_request(
    request_id: ProductID, body: UpdateRequest, user: AuthenticatedUser, session: Session,
    provider: Provider,
):
    async with session.begin():
        trade, product = await lock_trade(session, request_id, user.uid)
        required_uid = trade.buyer_uid if body.action == "cancel" else product.seller_uid
        if user.uid != required_uid:
            raise HTTPException(403, "This action is not allowed for your role")
        if trade.status != "pending":
            raise HTTPException(409, "Purchase request is no longer pending")

        if body.action == "approve":
            await approve_trade(trade, product, body.selected_method, session, provider)
            notify(session, trade.buyer_uid, "product", trade.id, "accepted")
        else:
            trade.status = "cancelled" if body.action == "cancel" else "rejected"
            clear_shipping_details(trade)
            recipient_uid = product.seller_uid if body.action == "cancel" else trade.buyer_uid
            notify(session, recipient_uid, "product", trade.id, trade.status)
    return describe_trade(trade, product)


@router.patch("/purchase-requests/{request_id}/shipping", response_model=TradeResponse)
async def update_mock_shipping(
    request_id: ProductID, body: UpdateShipping, user: AuthenticatedUser, session: Session,
):
    async with session.begin():
        trade, product = await lock_trade(session, request_id, user.uid)
        if user.uid != product.seller_uid:
            raise HTTPException(403, "This action is not allowed for your role")
        if NEXT_SHIPPING_STATUS.get(trade.shipping_status) != body.status:
            raise HTTPException(409, "Invalid mock shipping status transition")
        trade.shipping_status = body.status
        if body.status == "mock_delivered":
            trade.completed_at = utc_now()
        notify(session, trade.buyer_uid, "product", trade.id, body.status)
    return describe_trade(trade, product)


@router.patch("/purchase-requests/{request_id}/complete", response_model=TradeResponse)
async def complete_campus_fulfillment(
    request_id: ProductID, user: AuthenticatedUser, session: Session,
):
    async with session.begin():
        trade, product = await lock_trade(session, request_id, user.uid)
        if user.uid != trade.buyer_uid:
            raise HTTPException(403, "This action is not allowed for your role")
        if (
            trade.status != "purchased"
            or trade.selected_method not in {"campus_meetup", "campus_box"}
            or trade.completed_at is not None
        ):
            raise HTTPException(409, "Purchase is not awaiting campus receipt")
        trade.completed_at = utc_now()
        notify(session, product.seller_uid, "product", trade.id, "completed")
    return describe_trade(trade, product)
