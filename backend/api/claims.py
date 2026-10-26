from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from api.deps import get_claim_service, get_current_user
from core.errors import ok
from schemas.claims import ClaimCreate, ClaimListResponse, ClaimQuery, ClaimResponse, ClaimReview
from schemas.common import ErrorResponse
from services.claim_service import ClaimService

router = APIRouter(tags=["claims"])

ERRORS = {
    401: {"model": ErrorResponse},
    403: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
}
Id = Annotated[int, Path(ge=1, le=2**63 - 1)]
ClaimFilters = Annotated[ClaimQuery, Query()]


@router.post("/api/reports/{report_id}/claims", response_model=ClaimResponse, status_code=201, responses=ERRORS)
def submit_claim(
    report_id: Id,
    body: ClaimCreate,
    user: dict = Depends(get_current_user),
    service: ClaimService = Depends(get_claim_service),
):
    return ok({"claim": service.submit(user, report_id, body)})


@router.get("/api/reports/{report_id}/claims", response_model=ClaimListResponse, responses=ERRORS)
def claims_on_report(
    report_id: Id,
    query: ClaimFilters,
    user: dict = Depends(get_current_user),
    service: ClaimService = Depends(get_claim_service),
):
    return ok(service.list_for_report(user, report_id, query))


@router.get("/api/claims/mine", response_model=ClaimListResponse, responses=ERRORS)
def my_claims(
    query: ClaimFilters, user: dict = Depends(get_current_user), service: ClaimService = Depends(get_claim_service)
):
    return ok(service.list_mine(user, query))


@router.get("/api/claims/incoming", response_model=ClaimListResponse, responses=ERRORS)
def incoming_claims(
    query: ClaimFilters, user: dict = Depends(get_current_user), service: ClaimService = Depends(get_claim_service)
):
    return ok(service.list_incoming(user, query))


@router.get("/api/claims/{claim_id}", response_model=ClaimResponse, responses=ERRORS)
def get_claim(claim_id: Id, user: dict = Depends(get_current_user), service: ClaimService = Depends(get_claim_service)):
    return ok({"claim": service.get(user, claim_id)})


@router.post("/api/claims/{claim_id}/review", response_model=ClaimResponse, responses=ERRORS)
def review_claim(
    claim_id: Id,
    body: ClaimReview,
    user: dict = Depends(get_current_user),
    service: ClaimService = Depends(get_claim_service),
):
    return ok({"claim": service.review(user, claim_id, body)})
