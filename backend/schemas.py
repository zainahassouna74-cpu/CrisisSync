"""Shapes of the data that enters and leaves the API. Unknown fields are refused, so nobody can
send a risk level or a priority with a report."""
import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from .services.text import DIGITS


def text(low: int, high: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=low, max_length=high)]


Reason = text(3, 300)
Level = Literal["Low", "Medium", "High"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReportIn(Input):
    full_name: text(3, 120)
    citizen_id: str = Field(description="Fictional identifier such as DEMO-ID-000001")
    phone: str = Field(description="Fictional number such as 0500000001")
    camp_id: int
    neighborhood: text(2, 120)
    location: text(2, 200)
    landmark: text(2, 150)
    title: text(3, 200)
    description: text(10, 2000)
    category: str | None = Field(default=None, max_length=40)
    occurred_at: datetime | None = None

    @field_validator("citizen_id", "phone", mode="before")
    @classmethod
    def clean(cls, value):
        return re.sub(r"\s+", "", str(value or "")).translate(DIGITS).upper()

    @field_validator("citizen_id")
    @classmethod
    def only_demo_ids(cls, value):
        if not re.fullmatch(r"DEMO-ID-\d{6}", value):
            raise ValueError("استخدم معرّفًا تجريبيًا بالشكل DEMO-ID-000001، ولا تكتب رقم هوية حقيقيًا.")
        return value

    @field_validator("phone")
    @classmethod
    def only_demo_phones(cls, value):
        if not re.fullmatch(r"0500\d{6}", value):
            raise ValueError("استخدم رقمًا تجريبيًا من 10 أرقام يبدأ بـ 0500، ولا تكتب رقمًا حقيقيًا.")
        return value

    @field_validator("category", mode="before")
    @classmethod
    def empty_is_none(cls, value):
        return value or None


class ReportCreated(BaseModel):
    tracking_ref: str
    status: str
    category: str
    category_was_suggested: bool
    level: Level
    immediate_danger: bool
    priority_score: float
    joined_existing_incident: bool


class TrackOut(BaseModel):
    status: str
    category: str
    title: str
    submitted_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    timeline: list[dict]


class TextIn(Input):
    title: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=2000)


class LoginIn(Input):
    username: text(1, 100)
    password: str = Field(min_length=1, max_length=200)


class ProfileIn(Input):
    current_password: str = Field(max_length=200)
    full_name: text(3, 120) | None = None
    new_password: str | None = Field(default=None, max_length=200)


class IncidentEdit(Input):
    title: text(3, 200) | None = None
    category: str | None = Field(default=None, max_length=40)
    neighborhood: text(2, 120) | None = None
    landmark: text(2, 150) | None = None
    reason: Reason


class ActionIn(Input):
    action: Literal["review", "approve", "verify", "reject", "close", "reopen"]
    note: text(0, 300) = ""


class NoteIn(Input):
    note: text(0, 300) = ""


class ReasonIn(Input):
    reason: Reason


class ReleaseDecision(Input):
    approve: bool
    note: text(0, 300) = ""


class InterestsIn(Input):
    categories: list[str] = Field(min_length=1, max_length=40)


class RiskCorrection(Input):
    level: Level
    immediate_danger: bool
    reason: Reason


class MoveIn(Input):
    incident_id: int | None = None      # None = separate into a new incident
    reason: Reason


class IncidentOut(BaseModel):
    id: int
    title: str
    category: str
    camp_id: int
    camp: str
    governorate: str
    neighborhood: str
    landmark: str
    status: str
    verified: bool
    report_count: int
    distinct_reporters: int
    priority_score: float
    priority_level: Level
    base_level: Level
    immediate_danger: bool
    needs_review: bool
    taken: bool                       # someone is working on it
    institution_id: int | None        # who: only for the owner itself, the coordinator and the admin
    institution: str | None
    claim_status: str | None
    started: bool
    can_claim: bool
    interesting: bool
    mine: bool
    created_at: datetime
    updated_at: datetime


class IncidentPage(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[IncidentOut]


class IncidentDetail(IncidentOut):
    base_score: float
    repetition_bonus: float
    risk_explanation: str
    scored_at: datetime | None
    resolved_at: datetime | None
    release_reason: str | None
    related_incident_id: int | None
    reports: list[dict]
    status_history: list[dict]
    score_history: list[dict]


class RegisterIn(Input):
    """Public registration of an institution. It stays closed until the administrator approves it."""
    name: text(3, 150)
    kind: Literal["organization", "municipality"]
    about: text(10, 500)
    camp_ids: list[int] = Field(default_factory=list, max_length=200)      # empty = the whole Gaza Strip
    categories: list[str] = Field(min_length=1, max_length=40)
    full_name: text(3, 120)
    username: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_.-]{3,100}$")]
    password: str = Field(max_length=200)


class DecisionIn(Input):
    approve: bool
    note: text(0, 300) = ""


# ---- Administration ----

class CampIn(Input):
    code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z0-9-]{2,20}$")]
    name: text(3, 150)
    governorate: text(2, 60)
    active: bool = True


class CategoryIn(Input):
    code: Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{3,40}$")]
    name: text(2, 100)
    municipal: bool = False
    active: bool = True


class InstitutionIn(Input):
    name: text(3, 150)
    code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z0-9-]{2,50}$")]
    kind: Literal["organization", "municipality", "response_team"]
    camp_ids: list[int] = Field(min_length=1)
    categories: list[str] = Field(min_length=1)
    active: bool = True


class UserIn(Input):
    username: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_.-]{3,100}$")]
    full_name: text(3, 120)
    role: Literal["organization", "municipality", "coordinator", "admin"]
    camp_id: int | None = None
    institution_id: int | None = None
    active: bool = True
    password: str | None = Field(default=None, max_length=200)
