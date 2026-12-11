from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select, update

from app.models import Skill, SkillRequest, utc_now
from app.notifications import notify
from app.universities import can_request_listing, can_view_listing, listing_scope
from app.products import (
    MYSQL_INT_MAX,
    AuthenticatedUser,
    ProductID,
    Session,
    UTCDateTime,
    ensure_user,
)

router = APIRouter(prefix="/api/v1", tags=["skills"])

PriceType = Literal["fixed", "hourly", "quote"]
DeliveryMode = Literal["online", "on_campus", "both"]
RequestStatus = Literal["requested", "accepted", "declined", "completed", "cancelled"]
NextStatus = Literal["accepted", "declined", "completed", "cancelled"]
RequestRole = Literal["buyer", "seller"]
SkillTitle = Annotated[str, Field(min_length=1, max_length=120)]
SkillDescription = Annotated[str, Field(min_length=1, max_length=4000)]
SkillCategory = Annotated[str, Field(min_length=1, max_length=60)]
PositiveInteger = Annotated[int, Field(strict=True, gt=0, le=MYSQL_INT_MAX)]
SkillImagePath = Annotated[
    str,
    Field(
        max_length=255,
        pattern=r"^skill-photos/[^/\\\x00-\x1f]{1,128}/[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}\.(jpg|png|webp)$",
    ),
]
SnapshotSource = Literal["at_request", "legacy_baseline"]
ACTIVE_REQUEST_STATUSES = ("requested", "accepted")

REQUEST_ACTIONS = {
    "accepted": ("seller", {"requested"}),
    "declined": ("seller", {"requested"}),
    "completed": ("seller", {"accepted"}),
    "cancelled": ("buyer", {"requested", "accepted"}),
}


class SkillCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: SkillTitle
    description: SkillDescription
    category: SkillCategory
    price_type: PriceType
    price_yen: PositiveInteger | None = None
    delivery_mode: DeliveryMode
    duration_minutes: PositiveInteger | None = None
    image_path: SkillImagePath | None = None

    @model_validator(mode="after")
    def check_price(self):
        if self.price_type != "quote" and self.price_yen is None:
            raise ValueError("Fixed and hourly skills require price_yen")
        return self


class SkillUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: SkillTitle | None = None
    description: SkillDescription | None = None
    category: SkillCategory | None = None
    price_type: PriceType | None = None
    price_yen: PositiveInteger | None = None
    delivery_mode: DeliveryMode | None = None
    duration_minutes: PositiveInteger | None = None
    image_path: SkillImagePath | None = None

    @model_validator(mode="after")
    def check_updates(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to edit")
        return self


class SkillResponse(SkillCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    seller_uid: str
    university_id: int | None
    is_global: bool
    status: Literal["active"] = "active"
    created_at: UTCDateTime
    updated_at: UTCDateTime


class SkillRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message: str = Field(min_length=1, max_length=2000)


class SkillRequestUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: NextStatus


class SkillSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    price_type: PriceType
    price_yen: int | None


class SkillTerms(SkillCreate):
    source: SnapshotSource


class SkillRequestResponse(BaseModel):
    id: int
    skill_id: int
    skill: SkillSummary
    terms: SkillTerms
    seller_uid: str
    requester_uid: str
    message: str
    status: RequestStatus
    created_at: UTCDateTime
    updated_at: UTCDateTime


def skill_terms(skill: Skill, source: SnapshotSource) -> SkillTerms:
    fields = SkillCreate.model_validate(skill, from_attributes=True).model_dump()
    return SkillTerms(source=source, **fields)


def verify_image_owner(image_path: str | None, uid: str) -> None:
    # The schema only accepts a path under skill-photos/{uid}/ in the configured bucket.
    if image_path is not None and image_path.split("/")[1] != uid:
        raise HTTPException(422, "Skill image must belong to the seller")


def describe_request(request: SkillRequest, skill: Skill) -> SkillRequestResponse:
    terms = (
        SkillTerms.model_validate(request.skill_snapshot)
        if request.skill_snapshot is not None
        else skill_terms(skill, "legacy_baseline")
    )
    return SkillRequestResponse(
        id=request.id,
        skill_id=request.skill_id,
        skill=SkillSummary(
            id=skill.id, title=terms.title, price_type=terms.price_type, price_yen=terms.price_yen
        ),
        terms=terms,
        seller_uid=skill.seller_uid,
        requester_uid=request.requester_uid,
        message=request.message,
        status=request.status,
        created_at=request.created_at,
        updated_at=request.updated_at,
    )


@router.get("/skills", response_model=list[SkillResponse])
async def list_skills(
    session: Session, user: AuthenticatedUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=MYSQL_INT_MAX)] = 0,
):
    statement = (
        select(Skill)
        .where(Skill.withdrawn_at.is_(None), listing_scope(Skill, user))
        .order_by(Skill.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return (await session.scalars(statement)).all()


@router.get("/skills/{skill_id}", response_model=SkillResponse)
async def get_skill(skill_id: ProductID, session: Session, user: AuthenticatedUser):
    skill = await session.get(Skill, skill_id)
    if skill is None or skill.withdrawn_at is not None or not can_view_listing(skill, user):
        raise HTTPException(404, "Skill not found")
    return skill


@router.post("/skills", response_model=SkillResponse, status_code=201)
async def create_skill(body: SkillCreate, user: AuthenticatedUser, session: Session):
    verify_image_owner(body.image_path, user.uid)
    skill = Skill(seller_uid=user.uid, university_id=user.university_id, is_global=user.developer, **body.model_dump())
    async with session.begin():
        await ensure_user(session, user)
        session.add(skill)
    return skill


@router.patch("/skills/{skill_id}", response_model=SkillResponse)
async def update_skill(
    skill_id: ProductID, body: SkillUpdate, user: AuthenticatedUser, session: Session
):
    async with session.begin():
        # Request creation takes the same skill lock before reading its terms.
        skill = await session.get(Skill, skill_id, with_for_update=True)
        if skill is None or skill.withdrawn_at is not None:
            raise HTTPException(404, "Skill not found")
        if skill.seller_uid != user.uid:
            raise HTTPException(403, "Only the seller can edit this skill")

        active_request = (
            select(SkillRequest.id)
            .where(SkillRequest.skill_id == skill.id, SkillRequest.status.in_(ACTIVE_REQUEST_STATUSES))
            .limit(1)
            .with_for_update()
        )
        if await session.scalar(active_request) is not None:
            raise HTTPException(409, "Skill has active requests")

        updates = body.model_dump(exclude_unset=True)
        current = SkillCreate.model_validate(skill, from_attributes=True).model_dump()
        try:
            updated = SkillCreate.model_validate(current | updates)
        except ValidationError as exc:
            errors = [
                {**error, "loc": ("body", *error["loc"])}
                for error in exc.errors(include_context=False, include_url=False)
            ]
            raise RequestValidationError(errors) from exc
        verify_image_owner(updated.image_path, user.uid)

        # Older requests have no historical snapshot. Preserve their pre-edit baseline
        # without changing the request status, message or timestamps.
        await session.execute(
            update(SkillRequest)
            .where(SkillRequest.skill_id == skill.id, SkillRequest.skill_snapshot.is_(None))
            .values(
                skill_snapshot=skill_terms(skill, "legacy_baseline").model_dump(),
                updated_at=SkillRequest.updated_at,
            )
        )
        for field in updates:
            setattr(skill, field, getattr(updated, field))
    return skill




@router.post("/skills/{skill_id}/withdraw", status_code=204)
async def withdraw_skill(
    skill_id: ProductID, user: AuthenticatedUser, session: Session
):
    async with session.begin():
        skill = await session.get(Skill, skill_id, with_for_update=True)
        if skill is None or skill.withdrawn_at is not None:
            raise HTTPException(404, "Skill not found")
        if skill.seller_uid != user.uid:
            raise HTTPException(403, "Only the seller can withdraw this skill")

        active_request = (
            select(SkillRequest.id)
            .where(SkillRequest.skill_id == skill.id, SkillRequest.status.in_(ACTIVE_REQUEST_STATUSES))
            .limit(1)
            .with_for_update()
        )
        if await session.scalar(active_request) is not None:
            raise HTTPException(409, "Skill has active requests")
        skill.withdrawn_at = utc_now()
    return Response(status_code=204)

@router.post("/skills/{skill_id}/requests", response_model=SkillRequestResponse, status_code=201)
async def create_skill_request(
    skill_id: ProductID,
    body: SkillRequestCreate,
    user: AuthenticatedUser,
    session: Session,
):
    async with session.begin():
        skill = await session.get(Skill, skill_id, with_for_update=True)
        if skill is None or skill.withdrawn_at is not None or not await can_request_listing(session, skill, user):
            raise HTTPException(404, "Skill not found")
        if skill.seller_uid == user.uid:
            raise HTTPException(403, "You cannot request your own skill")

        await ensure_user(session, user)
        request = SkillRequest(
            skill_id=skill.id,
            requester_uid=user.uid,
            message=body.message, cross_campus_allowed=user.developer or skill.is_global,
            skill_snapshot=skill_terms(skill, "at_request").model_dump(),
        )
        session.add(request)
        await session.flush()
        notify(session, skill.seller_uid, "skill", request.id, "requested")
    return describe_request(request, skill)


@router.get("/me/skill-requests", response_model=list[SkillRequestResponse])
async def list_skill_requests(
    role: RequestRole,
    user: AuthenticatedUser,
    session: Session,
    active_only: bool = False,
    completed_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=MYSQL_INT_MAX)] = 0,
):
    if active_only and completed_only:
        raise HTTPException(422, "Choose either active_only or completed_only")
    participant = SkillRequest.requester_uid if role == "buyer" else Skill.seller_uid
    statement = (
        select(SkillRequest, Skill)
        .join(Skill)
        .where(participant == user.uid)
        .order_by(SkillRequest.id.desc())
        .limit(limit)
        .offset(offset)
    )
    if active_only:
        statement = statement.where(SkillRequest.status.in_(ACTIVE_REQUEST_STATUSES))
    if completed_only:
        statement = statement.where(SkillRequest.status == "completed")
    return [describe_request(request, skill) for request, skill in await session.execute(statement)]


@router.get("/skill-requests/{request_id}", response_model=SkillRequestResponse)
async def get_skill_request(request_id: ProductID, user: AuthenticatedUser, session: Session):
    statement = (
        select(SkillRequest, Skill).join(Skill)
        .where(
            SkillRequest.id == request_id,
            (SkillRequest.requester_uid == user.uid) | (Skill.seller_uid == user.uid),
        )
    )
    row = (await session.execute(statement)).one_or_none()
    if row is None:
        raise HTTPException(404, "Skill request not found")
    return describe_request(*row)


@router.patch("/skill-requests/{request_id}", response_model=SkillRequestResponse)
async def update_skill_request(
    request_id: ProductID,
    body: SkillRequestUpdate,
    user: AuthenticatedUser,
    session: Session,
):
    async with session.begin():
        # Serialize competing state changes to the same request.
        request = await session.get(SkillRequest, request_id, with_for_update=True)
        if request is None:
            raise HTTPException(404, "Skill request not found")
        skill = await session.get_one(Skill, request.skill_id)
        if user.uid not in {request.requester_uid, skill.seller_uid}:
            raise HTTPException(404, "Skill request not found")

        role, valid_statuses = REQUEST_ACTIONS[body.status]
        actor_uid = request.requester_uid if role == "buyer" else skill.seller_uid
        if user.uid != actor_uid:
            raise HTTPException(403, "This action is not allowed for your role")
        if request.status not in valid_statuses:
            raise HTTPException(409, "Invalid skill request status transition")
        request.status = body.status
        recipient_uid = skill.seller_uid if role == "buyer" else request.requester_uid
        event = "rejected" if body.status == "declined" else body.status
        notify(session, recipient_uid, "skill", request.id, event)
    return describe_request(request, skill)
