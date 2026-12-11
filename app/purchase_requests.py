from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from app.account import Pagination, PurchasedProduct
from app.meetup import MeetupChoice, MeetupSelection, MeetupStatus, agreement, current_time, slot_details, validate_slot
from app.models import MeetupPoint, Product, ProductPurchaseRequest, Purchase, utc_now
from app.notifications import notify
from app.products import (
    AuthenticatedUser, DeliveryMethods, ProductID, Session, UTCDateTime, ensure_user,
    pending_purchase_request,
)
from app.shipping import (
    DEMO_PARCEL, DeliveryMethod, Destination, MockShippingStatus, Parcel, ShippingProvider, ShippingQuote,
    ShippingUnavailable, get_shipping_provider,
)
from app.universities import can_request_listing

router = APIRouter(prefix="/api/v1", tags=["purchase requests"])
Provider = Annotated[ShippingProvider, Depends(get_shipping_provider)]
TradeStatus = Literal["pending", "purchased", "rejected", "cancelled"]
Role = Literal["buyer", "seller"]
FulfillmentStatus = Literal[
    "awaiting_campus_meetup", "awaiting_campus_box", "awaiting_shipping",
    "awaiting_shipping_receipt", "completed", "awaiting_payment",
    "awaiting_meetup_agreement", "awaiting_box_deposit"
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

    status: MockShippingStatus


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


class BuyerFees(BaseModel):
    method: DeliveryMethod
    buyer_delivery_fee_yen: int
    buyer_total_yen: int


class SellerFees(BaseModel):
    method: DeliveryMethod
    sales_fee_yen: int
    seller_box_fee_yen: int
    seller_shipping_cost_yen: int
    seller_proceeds_yen: int


class MeetupResponse(BaseModel):
    status: MeetupStatus
    buyer: dict | None
    seller: dict | None


class TradeBase(BaseModel):
    id: int
    product_id: int
    product: PurchasedProduct
    listing_university_id: int | None
    buyer_uid: str
    seller_uid: str
    status: TradeStatus
    requested_methods: DeliveryMethods
    selected_method: DeliveryMethod | None
    purchase_id: int | None
    price_yen: int
    simulation: Literal[True] = True
    settlement_status: Literal["estimated", "mock_settled", "none"]
    shipping_destination: Destination | None
    mock_tracking_number: str | None
    shipping_status: MockShippingStatus | None
    fulfillment_status: FulfillmentStatus | None
    completed_at: UTCDateTime | None
    approved_at: UTCDateTime | None
    paid_at: UTCDateTime | None
    box_deposited_at: UTCDateTime | None
    reserved: bool
    meetup: MeetupResponse | None
    created_at: UTCDateTime
    updated_at: UTCDateTime


class BuyerTrade(TradeBase):
    viewer_role: Literal["buyer"]
    estimates: list[BuyerFees]
    settlement: BuyerFees | None


class SellerTrade(TradeBase):
    viewer_role: Literal["seller"]
    estimates: list[SellerFees]
    settlement: SellerFees | None
    quoted_shipping_yen: int | None
    confirmed_shipping_yen: int | None


TradeResponse = Annotated[BuyerTrade | SellerTrade, Field(discriminator="viewer_role")]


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


def describe_trade(trade: ProductPurchaseRequest, product: Product, viewer_uid: str) -> TradeResponse:
    estimated_shipping = trade.shipping_quote["estimated_yen"] if trade.shipping_quote else None
    settled = trade.settlement
    meetup_status = agreement(trade.buyer_meetup, trade.seller_meetup, keep_agreed=trade.paid_at is not None)
    fulfillment = None
    if trade.completed_at is not None:
        fulfillment = "completed"
    elif trade.status == "purchased" or trade.paid_at is not None:
        fulfillment = APPROVED_NEXT_STEP.get(trade.selected_method)
        if trade.shipping_status == "mock_delivered":
            fulfillment = "awaiting_shipping_receipt"
        elif trade.paid_at is not None and trade.selected_method == "campus_box" and trade.box_deposited_at is None:
            fulfillment = "awaiting_box_deposit"
    elif trade.status == "pending" and trade.approved_at is not None:
        fulfillment = (
            "awaiting_meetup_agreement"
            if trade.selected_method == "campus_meetup" and meetup_status != "agreed"
            else "awaiting_payment"
        )
    methods = [trade.selected_method] if trade.selected_method else trade.requested_methods
    estimates = [
        fees(method, trade.price_yen, (estimated_shipping or 0) if method == "shipping" else 0).model_dump()
        for method in methods
    ] if settled is None and trade.status == "pending" else []
    agreement_details = None
    if trade.selected_method == "campus_meetup" and trade.approved_at is not None:
        agreement_details = MeetupResponse(
            status=meetup_status, buyer=slot_details(trade.buyer_meetup), seller=slot_details(trade.seller_meetup)
        )
    data = dict(
        id=trade.id, product_id=product.id, product=PurchasedProduct.model_validate(product),
        listing_university_id=product.university_id,
        buyer_uid=trade.buyer_uid, seller_uid=product.seller_uid, status=trade.status,
        requested_methods=trade.requested_methods, selected_method=trade.selected_method,
        purchase_id=trade.purchase_id, price_yen=trade.price_yen,
        settlement_status="mock_settled" if settled else ("estimated" if estimates else "none"),
        shipping_destination=trade.shipping_destination,
        mock_tracking_number=trade.mock_tracking_number, shipping_status=trade.shipping_status,
        fulfillment_status=fulfillment, completed_at=trade.completed_at, approved_at=trade.approved_at,
        paid_at=trade.paid_at, box_deposited_at=trade.box_deposited_at, meetup=agreement_details,
        reserved=trade.paid_at is not None and trade.completed_at is None,
        created_at=trade.created_at, updated_at=trade.updated_at,
    )
    if viewer_uid == trade.buyer_uid:
        return BuyerTrade(
            **data, viewer_role="buyer", estimates=[BuyerFees.model_validate(item) for item in estimates],
            settlement=BuyerFees.model_validate(settled) if settled else None,
        )
    return SellerTrade(
        **data, viewer_role="seller", estimates=[SellerFees.model_validate(item) for item in estimates],
        settlement=SellerFees.model_validate(settled) if settled else None,
        quoted_shipping_yen=estimated_shipping,
        confirmed_shipping_yen=(
            settled["seller_shipping_cost_yen"] if settled and trade.selected_method == "shipping" else None
        ),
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
        if product is None or product.withdrawn_at is not None or not await can_request_listing(session, product, user):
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
            shipping_quote=quote, cross_campus_allowed=user.developer or product.is_global,
            **body.model_dump(),
        )
        session.add(trade)
        await session.flush()
        notify(session, product.seller_uid, "product", trade.id, "requested")
    return describe_trade(trade, product, user.uid)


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
        )
        statement = statement.where((ProductPurchaseRequest.status == "pending") | awaiting_fulfillment)
    if page.completed_only:
        statement = statement.where(
            ProductPurchaseRequest.completed_at.is_not(None)
        )
    return [describe_trade(trade, product, user.uid) for trade, product in await session.execute(statement)]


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
    return describe_trade(*row, user.uid)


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


@router.patch("/purchase-requests/{request_id}", response_model=TradeResponse)
async def update_purchase_request(
    request_id: ProductID, body: UpdateRequest, user: AuthenticatedUser, session: Session,
):
    async with session.begin():
        trade, product = await lock_trade(session, request_id, user.uid)
        actor_uid = trade.buyer_uid if body.action == "cancel" else product.seller_uid
        if user.uid != actor_uid:
            raise HTTPException(403, "This action is not allowed for your role")
        if trade.status != "pending" or trade.paid_at is not None:
            raise HTTPException(409, "Purchase request is no longer open for this action")
        if body.action != "cancel" and trade.approved_at is not None:
            raise HTTPException(409, "Purchase request is already approved")
        if body.action == "approve":
            if body.selected_method not in trade.requested_methods:
                raise HTTPException(422, "Select one of the buyer's requested methods")
            if product.withdrawn_at is not None or product.status != "available":
                raise HTTPException(409, "Product is no longer available")
            if body.selected_method == "campus_meetup" and product.university_id is None:
                raise HTTPException(409, "Listing university is required for campus meetup")
            trade.selected_method = body.selected_method
            trade.approved_at = utc_now()
            if body.selected_method != "shipping":
                clear_shipping_details(trade)
            notify(session, trade.buyer_uid, "product", trade.id, "accepted")
        else:
            trade.status = "cancelled" if body.action == "cancel" else "rejected"
            clear_shipping_details(trade)
            recipient_uid = product.seller_uid if body.action == "cancel" else trade.buyer_uid
            notify(session, recipient_uid, "product", trade.id, trade.status)
    return describe_trade(trade, product, user.uid)


@router.put("/purchase-requests/{request_id}/meetup", response_model=TradeResponse)
async def select_meetup(
    request_id: ProductID, body: MeetupSelection, user: AuthenticatedUser, session: Session,
):
    async with session.begin():
        trade, product = await lock_trade(session, request_id, user.uid)
        if trade.status != "pending" or trade.approved_at is None or trade.paid_at is not None or trade.selected_method != "campus_meetup":
            raise HTTPException(409, "Purchase is not open for meetup selection")
        validate_slot(body)
        point = await session.get(MeetupPoint, body.point_id)
        if point is None or point.university_id != product.university_id:
            raise HTTPException(404, "Meetup point not found")
        buyer = user.uid == trade.buyer_uid
        field = "buyer_meetup" if buyer else "seller_meetup"
        choice = body.model_dump()
        if getattr(trade, field) != choice:
            setattr(trade, field, choice)
            trade.meetup_revision += 1
            event = "meetup_agreed" if agreement(trade.buyer_meetup, trade.seller_meetup) == "agreed" else "meetup_selected"
            notify(session, product.seller_uid if buyer else trade.buyer_uid, "product", trade.id, event, str(trade.meetup_revision))
    return describe_trade(trade, product, user.uid)


@router.patch("/purchase-requests/{request_id}/pay", response_model=TradeResponse)
async def mock_pay(request_id: ProductID, user: AuthenticatedUser, session: Session):
    async with session.begin():
        trade, product = await lock_trade(session, request_id, user.uid)
        if user.uid != trade.buyer_uid:
            raise HTTPException(403, "Only the buyer can pay")
        if trade.status != "pending" or trade.approved_at is None or trade.paid_at is not None or trade.selected_method is None:
            raise HTTPException(409, "Purchase is not awaiting payment")
        if trade.selected_method == "campus_meetup":
            if agreement(trade.buyer_meetup, trade.seller_meetup) != "agreed":
                raise HTTPException(409, "Agree on a future meetup slot before paying")
            choice = MeetupChoice.model_validate(trade.buyer_meetup)
            point = await session.get(MeetupPoint, choice.point_id)
            if point is None or point.university_id != product.university_id:
                raise HTTPException(409, "Agree on a meetup point at the listing university before paying")
        trade.paid_at = utc_now()
        if trade.selected_method != "shipping":
            trade.settlement = fees(trade.selected_method, trade.price_yen).model_dump()
        notify(session, product.seller_uid, "product", trade.id, "paid")
    return describe_trade(trade, product, user.uid)


@router.patch("/purchase-requests/{request_id}/box-deposit", response_model=TradeResponse)
async def mock_box_deposit(request_id: ProductID, user: AuthenticatedUser, session: Session):
    async with session.begin():
        trade, product = await lock_trade(session, request_id, user.uid)
        if user.uid != product.seller_uid:
            raise HTTPException(403, "Only the seller can record a deposit")
        if trade.status != "pending" or trade.paid_at is None or trade.selected_method != "campus_box" or trade.box_deposited_at is not None:
            raise HTTPException(409, "Purchase is not awaiting box deposit")
        trade.box_deposited_at = utc_now()
        notify(session, trade.buyer_uid, "product", trade.id, "box_deposited")
    return describe_trade(trade, product, user.uid)


@router.patch("/purchase-requests/{request_id}/shipping", response_model=TradeResponse)
async def update_mock_shipping(
    request_id: ProductID, body: UpdateShipping, user: AuthenticatedUser, session: Session,
    provider: Provider,
):
    async with session.begin():
        trade, product = await lock_trade(session, request_id, user.uid)
        if user.uid != product.seller_uid:
            raise HTTPException(403, "This action is not allowed for your role")
        if trade.selected_method != "shipping" or (trade.paid_at is None and trade.status != "purchased"):
            raise HTTPException(409, "Purchase is not paid for shipping")
        if trade.shipping_status is None and body.status == "mock_label_created":
            try:
                shipment = provider.arrange(
                    trade.id, Destination.model_validate(trade.shipping_destination),
                    Parcel.model_validate(trade.shipping_parcel) if trade.shipping_parcel else DEMO_PARCEL,
                    ShippingQuote(**trade.shipping_quote),
                )
            except ShippingUnavailable as exc:
                raise HTTPException(503, "Mock shipping provider unavailable") from exc
            trade.mock_tracking_number = shipment.tracking_number
            trade.settlement = fees("shipping", trade.price_yen, shipment.confirmed_yen).model_dump()
        elif NEXT_SHIPPING_STATUS.get(trade.shipping_status) != body.status:
            raise HTTPException(409, "Invalid mock shipping status transition")
        trade.shipping_status = body.status
        notify(session, trade.buyer_uid, "product", trade.id, body.status)
    return describe_trade(trade, product, user.uid)


@router.patch("/purchase-requests/{request_id}/complete", response_model=TradeResponse)
async def confirm_receipt(request_id: ProductID, user: AuthenticatedUser, session: Session):
    async with session.begin():
        trade, product = await lock_trade(session, request_id, user.uid)
        if user.uid != trade.buyer_uid:
            raise HTTPException(403, "This action is not allowed for your role")
        legacy_purchase = trade.status == "purchased"
        if trade.completed_at is not None or trade.selected_method is None or (not legacy_purchase and (trade.status != "pending" or trade.paid_at is None)):
            raise HTTPException(409, "Purchase is not awaiting receipt")
        if trade.selected_method == "shipping" and trade.shipping_status != "mock_delivered":
            raise HTTPException(409, "Mock shipment has not been delivered")
        if not legacy_purchase:
            if trade.selected_method == "campus_box" and trade.box_deposited_at is None:
                raise HTTPException(409, "Box deposit has not been recorded")
            if trade.selected_method == "campus_meetup" and MeetupChoice.model_validate(trade.buyer_meetup).starts_at > current_time():
                raise HTTPException(409, "Meetup slot has not started")
            if product.status != "available" or product.withdrawn_at is not None:
                raise HTTPException(409, "Product is no longer available")
            purchase = Purchase(
                product_id=product.id, buyer_uid=trade.buyer_uid, price_yen=trade.price_yen,
                purchased_at=trade.paid_at,
            )
            session.add(purchase)
            await session.flush()
            trade.purchase_id = purchase.id
            trade.status = "purchased"
            product.status = "sold"
        trade.completed_at = utc_now()
        notify(session, product.seller_uid, "product", trade.id, "completed")
    return describe_trade(trade, product, user.uid)
