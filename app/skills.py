from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from app.models import Skill, SkillRequest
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

REQUEST_ACTIONS = {
    "accepted": ("seller", {"requested"}),
    "declined": ("seller", {"requested"}),
    "completed": ("seller", {"accepted"}),
    "cancelled": ("buyer", {"requested", "accepted"}),
}


class SkillCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=4000)
    category: str = Field(min_length=1, max_length=60)
    price_type: PriceType
    price_yen: int | None = Field(default=None, strict=True, gt=0, le=MYSQL_INT_MAX)
    delivery_mode: DeliveryMode
    duration_minutes: int | None = Field(default=None, strict=True, gt=0, le=MYSQL_INT_MAX)

    @model_validator(mode="after")
    def check_price(self):
        if self.price_type != "quote" and self.price_yen is None:
            raise ValueError("Fixed and hourly skills require price_yen")
        return self


class SkillResponse(SkillCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    seller_uid: str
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


class SkillRequestResponse(BaseModel):
    id: int
    skill_id: int
    skill: SkillSummary
    seller_uid: str
    requester_uid: str
    message: str
    status: RequestStatus
    created_at: UTCDateTime
    updated_at: UTCDateTime


def describe_request(request: SkillRequest, skill: Skill) -> SkillRequestResponse:
    return SkillRequestResponse(
        id=request.id,
        skill_id=request.skill_id,
        skill=SkillSummary.model_validate(skill),
        seller_uid=skill.seller_uid,
        requester_uid=request.requester_uid,
        message=request.message,
        status=request.status,
        created_at=request.created_at,
        updated_at=request.updated_at,
    )


@router.get("/skills", response_model=list[SkillResponse])
async def list_skills(
    session: Session,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=MYSQL_INT_MAX)] = 0,
):
    statement = select(Skill).order_by(Skill.id.desc()).limit(limit).offset(offset)
    return (await session.scalars(statement)).all()


@router.get("/skills/{skill_id}", response_model=SkillResponse)
async def get_skill(skill_id: ProductID, session: Session):
    skill = await session.get(Skill, skill_id)
    if skill is None:
        raise HTTPException(404, "Skill not found")
    return skill


@router.post("/skills", response_model=SkillResponse, status_code=201)
async def create_skill(body: SkillCreate, user: AuthenticatedUser, session: Session):
    skill = Skill(seller_uid=user.uid, **body.model_dump())
    async with session.begin():
        await ensure_user(session, user)
        session.add(skill)
    return skill


@router.post("/skills/{skill_id}/requests", response_model=SkillRequestResponse, status_code=201)
async def create_skill_request(
    skill_id: ProductID,
    body: SkillRequestCreate,
    user: AuthenticatedUser,
    session: Session,
):
    async with session.begin():
        skill = await session.get(Skill, skill_id)
        if skill is None:
            raise HTTPException(404, "Skill not found")
        if skill.seller_uid == user.uid:
            raise HTTPException(403, "You cannot request your own skill")

        await ensure_user(session, user)
        request = SkillRequest(skill_id=skill.id, requester_uid=user.uid, message=body.message)
        session.add(request)
    return describe_request(request, skill)


@router.get("/me/skill-requests", response_model=list[SkillRequestResponse])
async def list_skill_requests(
    role: RequestRole,
    user: AuthenticatedUser,
    session: Session,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=MYSQL_INT_MAX)] = 0,
):
    participant = SkillRequest.requester_uid if role == "buyer" else Skill.seller_uid
    statement = (
        select(SkillRequest, Skill)
        .join(Skill)
        .where(participant == user.uid)
        .order_by(SkillRequest.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [describe_request(request, skill) for request, skill in await session.execute(statement)]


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
    return describe_request(request, skill)
