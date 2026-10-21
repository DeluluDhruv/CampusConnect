"""Shapes and validation rules for report requests and responses. The browser is never trusted:
everything is checked again here, and the owner is never taken from the request."""
import re
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from core.constants import CATEGORIES, DEFAULT_PAGE_SIZE, LOCATIONS, MAX_PAGE_SIZE, SINCE_DAYS

CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
EMAIL_LIKE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
LONG_NUMBER = re.compile(r"\d{9,}")
MAX_AGE_DAYS = 730  # reports can describe things lost/found up to two years ago


def _text(value: str, label: str, minimum: int, maximum: int) -> str:
    value = value.strip()
    if CONTROL_CHARS.search(value):
        raise ValueError(f"{label} contains characters that are not allowed.")
    if len(value) < minimum:
        raise ValueError(f"{label} must be at least {minimum} characters." if minimum > 1 else f"Enter {label.lower()}.")
    if len(value) > maximum:
        raise ValueError(f"{label} must be {maximum} characters or fewer.")
    return value


def _no_sensitive_identifiers(value: str, label: str) -> str:
    """Public text must not carry phone numbers, ID numbers or email addresses (a simple safety check, not perfect)."""
    squeezed = re.sub(r"[\s\-.]", "", value)
    if LONG_NUMBER.search(squeezed) or EMAIL_LIKE.search(value):
        raise ValueError(f"{label} looks like it contains a phone number, ID number or email address. Please leave those out.")
    return value


def _contains_answer(question: str, answer: str) -> bool:
    """True if the public question gives the private answer away (a simple check: the answer appears inside the question)."""
    a, q = re.sub(r"\s+", " ", answer.strip().lower()), re.sub(r"\s+", " ", question.strip().lower())
    return len(a) >= 3 and a in q


class _ReportFields(BaseModel):
    """Field rules shared by create and update."""

    @field_validator("title", check_fields=False)
    @classmethod
    def _title(cls, v):
        return None if v is None else _no_sensitive_identifiers(_text(v, "Title", 3, 100), "Title")

    @field_validator("description", check_fields=False)
    @classmethod
    def _description(cls, v):
        return None if v is None else _no_sensitive_identifiers(_text(v, "Description", 10, 1000), "Description")

    @field_validator("distinguishing_details", check_fields=False)
    @classmethod
    def _details(cls, v):
        if v is None or not v.strip():
            return None
        return _no_sensitive_identifiers(_text(v, "Distinguishing details", 1, 500), "Distinguishing details")

    @field_validator("private_verification_detail", check_fields=False)
    @classmethod
    def _private(cls, v):
        if v is None or not v.strip():
            return None
        return _text(v, "The private detail", 3, 200)  # kept private, so identifiers are not blocked here

    @field_validator("verification_question", check_fields=False)
    @classmethod
    def _question(cls, v):
        """A short PUBLIC question asked of claimants. It must not carry phone/ID numbers or email addresses."""
        if v is None or not v.strip():
            return None
        return _no_sensitive_identifiers(_text(v, "The verification question", 5, 200), "The verification question")

    @field_validator("category", check_fields=False)
    @classmethod
    def _category(cls, v):
        if v is not None and v not in CATEGORIES:
            raise ValueError("Choose one of the listed categories.")
        return v

    @field_validator("location", check_fields=False)
    @classmethod
    def _location(cls, v):
        if v is not None and v not in LOCATIONS:
            raise ValueError("Choose one of the listed locations.")
        return v

    @field_validator("event_date", check_fields=False)
    @classmethod
    def _date(cls, v):
        if v is None:
            return v
        today = date.today()
        if v > today:
            raise ValueError("The date cannot be in the future.")
        if v < today - timedelta(days=MAX_AGE_DAYS):
            raise ValueError("The date is too long ago for a lost-and-found report.")
        return v


class ReportCreate(_ReportFields):
    model_config = ConfigDict(extra="forbid")  # an injected "user_id", "status" or "id" is refused, not ignored

    report_type: Literal["lost", "found"]
    title: str
    category: str
    description: str
    location: str
    event_date: date
    distinguishing_details: str | None = None
    private_verification_detail: str | None = None
    verification_question: str | None = None

    @model_validator(mode="after")
    def _type_rules(self):
        if self.report_type == "found" and not self.private_verification_detail:
            raise ValueError("A found report needs one private detail only the owner would know.")
        if self.report_type == "lost" and self.private_verification_detail:
            raise ValueError("The private verification detail is only for found reports.")
        if self.report_type == "lost" and self.verification_question:
            raise ValueError("The verification question is only for found reports.")
        if self.verification_question and self.private_verification_detail and _contains_answer(self.verification_question, self.private_verification_detail):
            raise ValueError("The verification question must not contain the private answer.")
        return self


class ReportUpdate(_ReportFields):
    """Partial update: send only the fields you want to change. The type and status cannot be changed here."""
    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    category: str | None = None
    description: str | None = None
    location: str | None = None
    event_date: date | None = None
    distinguishing_details: str | None = None
    private_verification_detail: str | None = None
    verification_question: str | None = None

    @model_validator(mode="after")
    def _not_empty(self):
        if not self.model_fields_set:
            raise ValueError("Send at least one field to change.")
        for required in ("title", "category", "description", "location", "event_date"):
            if required in self.model_fields_set and getattr(self, required) is None:
                raise ValueError(f"{required} cannot be empty.")
        return self


class StatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["open", "resolved", "closed"]  # "claim_pending" is set only by the claims workflow (later)


class ReportQuery(BaseModel):
    """Validated search/filter/pagination parameters (from the URL query string)."""
    model_config = ConfigDict(extra="forbid")

    q: str | None = Field(default=None, max_length=100)
    type: Literal["lost", "found"] | None = None
    category: str | None = None
    location: str | None = None
    status: Literal["open", "claim_pending", "resolved", "closed"] | None = None
    since: int | None = None
    page: int = Field(default=1, ge=1, le=10_000)
    page_size: int = Field(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE)

    @field_validator("since")
    @classmethod
    def _since(cls, v):
        if v is not None and v not in SINCE_DAYS:
            raise ValueError("Choose 7, 30 or 90 days.")
        return v

    @field_validator("q")
    @classmethod
    def _q(cls, v):
        v = (v or "").strip()
        return v or None

    @field_validator("category")
    @classmethod
    def _category(cls, v):
        if v and v not in CATEGORIES:
            raise ValueError("Unknown category.")
        return v or None

    @field_validator("location")
    @classmethod
    def _location(cls, v):
        if v and v not in LOCATIONS:
            raise ValueError("Unknown location.")
        return v or None


class ReportSummary(BaseModel):
    id: int
    report_type: str
    title: str
    category: str
    description: str
    location: str
    event_date: date
    status: str
    has_photo: bool
    created_at: datetime


class ReportDetail(ReportSummary):
    distinguishing_details: str | None = None
    updated_at: datetime
    resolved_at: datetime | None = None
    is_owner: bool = False
    private_verification_detail: str | None = None  # ONLY ever filled in for the owner
    verification_question: str | None = None        # public: it is the question claimants are asked (the answer is private)


class ReportDetailData(BaseModel):
    report: ReportDetail


class ReportDetailResponse(BaseModel):
    ok: bool
    data: ReportDetailData


class ReportListData(BaseModel):
    items: list[ReportSummary]
    page: int
    page_size: int
    total: int
    total_pages: int


class ReportListResponse(BaseModel):
    ok: bool
    data: ReportListData
