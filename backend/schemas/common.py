"""Pydantic models describing the JSON the API returns (also used for the /docs page)."""
from pydantic import BaseModel


class HealthData(BaseModel):
    status: str
    service: str
    version: str


class HealthResponse(BaseModel):
    ok: bool
    data: HealthData


class DbHealthData(BaseModel):
    database: str


class DbHealthResponse(BaseModel):
    ok: bool
    data: DbHealthData


class ErrorBody(BaseModel):
    code: str
    message: str
    fields: list[dict] | None = None


class ErrorResponse(BaseModel):
    ok: bool = False
    error: ErrorBody
