from fastapi import APIRouter, Request

from core.config import APP_VERSION
from core.errors import ok
from schemas.common import DbHealthResponse, ErrorResponse, HealthResponse

router = APIRouter(prefix="/api/health", tags=["health"])


@router.get("", response_model=HealthResponse)
def health():
    """Is the API process running? Does not touch the database."""
    return ok({"status": "running", "service": "campusconnect-api", "version": APP_VERSION})


@router.get("/db", response_model=DbHealthResponse, responses={503: {"model": ErrorResponse}})
def health_db(request: Request):
    """Can the API reach MySQL? Raises a 503 with a safe message if not."""
    request.app.state.db.ping()
    return ok({"database": "connected"})
