from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from api.deps import get_current_user, get_matching_service
from core.errors import ok
from schemas.common import ErrorResponse
from schemas.suggestions import SuggestionsResponse
from services.matching_service import DEFAULT_TOP_N, MAX_TOP_N, MatchingService

router = APIRouter(tags=["suggestions"])
ERRORS = {401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 409: {"model": ErrorResponse},
          503: {"model": ErrorResponse}}


@router.get("/api/reports/{report_id}/suggestions", response_model=SuggestionsResponse, responses=ERRORS)
def report_suggestions(report_id: Annotated[int, Path(ge=1, le=2**63 - 1)], limit: Annotated[int, Query(ge=1, le=MAX_TOP_N)] = DEFAULT_TOP_N,
                       user: dict = Depends(get_current_user), service: MatchingService = Depends(get_matching_service)):
    """Possible matches for MY open report: similar reports of the opposite type, with the shared words that explain each score.

    Read-only. A suggestion is a similarity hint: not a probability, not proof of ownership, and it never approves anything."""
    return ok(service.suggest(user, report_id, limit))
