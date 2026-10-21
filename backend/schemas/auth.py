"""Shapes of the authentication requests and responses."""
import re

from pydantic import BaseModel, ConfigDict, field_validator

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
MAX_PASSWORD = 128  # a ceiling stops people from sending huge strings to the (deliberately slow) hasher


def _clean_email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or not EMAIL_RE.match(value):
        raise ValueError("Enter a valid email address.")
    return value


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")  # reject unexpected fields, for example an injected "role" or "id"

    display_name: str
    email: str
    password: str

    @field_validator("display_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not 1 <= len(v) <= 100:
            raise ValueError("Enter your name (up to 100 characters).")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return _clean_email(v)

    @field_validator("password")
    @classmethod
    def _password(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Use at least 8 characters.")
        if len(v) > MAX_PASSWORD:
            raise ValueError(f"Use at most {MAX_PASSWORD} characters.")
        return v


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str
    password: str

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not v:
            raise ValueError("Enter your email address.")
        return v

    @field_validator("password")
    @classmethod
    def _password(cls, v: str) -> str:
        if not v:
            raise ValueError("Enter your password.")
        if len(v) > MAX_PASSWORD:
            raise ValueError("That password is too long.")
        return v


class UserPublic(BaseModel):
    """What the API may say about a user. Never includes the password hash or private contact details."""
    id: int
    email: str
    display_name: str
    role: str


class UserData(BaseModel):
    user: UserPublic


class UserResponse(BaseModel):
    ok: bool
    data: UserData


class LogoutData(BaseModel):
    logged_out: bool


class LogoutResponse(BaseModel):
    ok: bool
    data: LogoutData
