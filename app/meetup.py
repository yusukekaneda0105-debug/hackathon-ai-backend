from datetime import UTC, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.universities import CampusUser

router = APIRouter(prefix="/api/v1", tags=["meetup"])
JST = timezone(timedelta(hours=9))
MeetupStatus = Literal["unselected", "one_selected", "mismatch", "agreed"]


def current_time() -> datetime:
    return datetime.now(UTC)


def slot_id(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


class MeetupSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    point_id: int = Field(strict=True, gt=0, le=2_147_483_647)
    slot_id: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00Z$", max_length=20)


class MeetupChoice(MeetupSelection):
    @property
    def starts_at(self) -> datetime:
        return datetime.fromisoformat(self.slot_id)


def slot_details(selected: dict | None) -> dict | None:
    if selected is None:
        return None
    return {**selected, "starts_at_jst": MeetupChoice.model_validate(selected).starts_at.astimezone(JST).isoformat()}


def validate_slot(choice: MeetupSelection) -> None:
    now = current_time()
    try:
        moment = datetime.fromisoformat(choice.slot_id)
    except ValueError as exc:
        raise HTTPException(422, "Invalid meetup slot") from exc
    if moment.minute not in (0, 30) or not now < moment <= now + timedelta(days=14):
        raise HTTPException(422, "Select a future 30-minute slot within 14 days")


def agreement(buyer: dict | None, seller: dict | None, *, keep_agreed: bool = False) -> MeetupStatus:
    if buyer is None and seller is None:
        return "unselected"
    if buyer is None or seller is None:
        return "one_selected"
    if buyer != seller:
        return "mismatch"
    return "agreed" if keep_agreed or MeetupChoice.model_validate(buyer).starts_at > current_time() else "mismatch"


@router.get("/meetup-slots")
def meetup_slots(_user: CampusUser) -> list[dict[str, str]]:
    now = current_time()
    first = now.replace(minute=(now.minute // 30) * 30, second=0, microsecond=0) + timedelta(minutes=30)
    count = (now + timedelta(days=14) - first) // timedelta(minutes=30) + 1
    moments = (first + timedelta(minutes=30 * index) for index in range(count))
    return [{"id": slot_id(moment), "starts_at_jst": moment.astimezone(JST).isoformat()} for moment in moments]
