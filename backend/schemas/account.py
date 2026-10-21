"""Shapes for the account's private hand-over contact (Phase 10)."""
from pydantic import BaseModel, ConfigDict, field_validator

from schemas.reports import CONTROL_CHARS


class ContactUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contact_info: str | None = None   # null or empty clears it

    @field_validator("contact_info")
    @classmethod
    def _contact(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = " ".join(v.split())
        if CONTROL_CHARS.search(v):
            raise ValueError("The contact details contain characters that are not allowed.")
        if not 3 <= len(v) <= 255:
            raise ValueError("Use between 3 and 255 characters, for example how the other person can reach you to hand the item over.")
        return v


class ContactData(BaseModel):
    contact_info: str | None


class ContactResponse(BaseModel):
    ok: bool
    data: ContactData
