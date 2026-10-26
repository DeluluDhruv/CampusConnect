from fastapi import APIRouter, Request

from core.config import APP_VERSION
from core.errors import ok
from schemas.common import DbHealthResponse, ErrorResponse, HealthResponse

router = APIRouter(prefix="/api/health", tags=["health"])


@router.get("", response_model=HealthResponse)
def health():
    return ok({"status": "running", "service": "campusconnect-api", "version": APP_VERSION})


@router.get("/db", response_model=DbHealthResponse, responses={503: {"model": ErrorResponse}})
def health_db(request: Request):
    request.app.state.db.ping()
    return ok({"database": "connected"})
