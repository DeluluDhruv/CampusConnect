"""Shapes and validation for claim requests and responses. The claimant and reviewer always come from the session."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from core.constants import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from schemas.reports import CONTROL_CHARS, EMAIL_LIKE, LONG_NUMBER
import re


def _clean(value: str, label: str, minimum: int, maximum: int, *, block_identifiers: bool) -> str:
    value = value.strip()
    if CONTROL_CHARS.search(value):
        raise ValueError(f"{label} contains characters that are not allowed.")
    if len(value) < minimum:
        raise ValueError(f"{label} must be at least {minimum} characters.")
    if len(value) > maximum:
        raise ValueError(f"{label} must be {maximum} characters or fewer.")
    if block_identifiers and (LONG_NUMBER.search(re.sub(r"[\s\-.]", "", value)) or EMAIL_LIKE.search(value)):
        raise ValueError(f"{label} looks like it contains a phone number, ID number or email address. Please leave those out.")
    return value


class ClaimCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a "claimant_id" or "status" in the body is refused

    message: str

    @field_validator("message")
    @classmethod
    def _message(cls, v: str) -> str:
        return _clean(v, "Your explanation", 10, 500, block_identifiers=True)


class ClaimReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    note: str | None = None

    @field_validator("note")
    @classmethod
    def _note(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        return _clean(v, "The note", 1, 500, block_identifiers=False)


class ClaimQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["pending", "approved", "rejected", "withdrawn"] | None = None
    report_id: int | None = Field(default=None, ge=1, le=2**63 - 1)
    page: int = Field(default=1, ge=1, le=10_000)
    page_size: int = Field(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE)


class ClaimReportInfo(BaseModel):
    id: int
    title: str
    report_type: str
    status: str


class ClaimerInfo(BaseModel):
    display_name: str  # the only personal detail an owner sees about a claimant (no email, no contact info)


class Counterparty(BaseModel):
    """The OTHER person in an APPROVED claim, so the two can arrange the hand-over. Never present before approval."""
    display_name: str
    contact_info: str | None = None   # None when that person has not added contact details


class ClaimView(BaseModel):
    id: int
    role: str                       # "claimant" or "owner": which side of the claim the viewer is
    report: ClaimReportInfo
    message: str
    status: str
    review_note: str | None = None
    created_at: datetime
    reviewed_at: datetime | None = None
    claimant: ClaimerInfo | None = None  # filled in only for the report owner
    counterparty: Counterparty | None = None  # filled in only when the claim is approved, and only for the two parties


class ClaimData(BaseModel):
    claim: ClaimView


class ClaimResponse(BaseModel):
    ok: bool
    data: ClaimData


class ClaimListData(BaseModel):
    items: list[ClaimView]
    page: int
    page_size: int
    total: int
    total_pages: int


class ClaimListResponse(BaseModel):
    ok: bool
    data: ClaimListData
