from typing import Annotated

from fastapi import APIRouter, Depends, File, Path, Query, Request, UploadFile
from fastapi.responses import FileResponse

from api.deps import get_current_user, get_optional_user, get_report_service
from core.errors import ok
from schemas.common import ErrorResponse
from schemas.reports import (
    ReportCreate, ReportDetailResponse, ReportListResponse, ReportQuery, ReportUpdate, StatusChange,
)
from services.photo_service import MAX_UPLOAD_BYTES, InvalidPhoto
from services.report_service import ReportService

router = APIRouter(prefix="/api/reports", tags=["reports"])

ERRORS = {401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse},
          409: {"model": ErrorResponse}, 503: {"model": ErrorResponse}}
ReportId = Annotated[int, Path(ge=1, le=2**63 - 1, description="Report id")]
Query_ = Annotated[ReportQuery, Query()]


# NOTE: "/mine" is declared before "/{report_id}" so the word "mine" is not read as an id.
@router.get("/mine", response_model=ReportListResponse, responses=ERRORS)
def my_reports(query: Query_, user: dict = Depends(get_current_user), service: ReportService = Depends(get_report_service)):
    """The logged-in user's own reports, including closed ones."""
    return ok(service.list_mine(user, query))


@router.get("", response_model=ReportListResponse, responses=ERRORS)
def list_reports(query: Query_, service: ReportService = Depends(get_report_service)):
    """Public list. Supports search (q), filters (type, category, location, status, since) and pagination."""
    return ok(service.list_public(query))


@router.post("", response_model=ReportDetailResponse, status_code=201, responses=ERRORS)
def create_report(body: ReportCreate, user: dict = Depends(get_current_user), service: ReportService = Depends(get_report_service)):
    """Create a report. The owner is the logged-in user; any user id in the body is rejected."""
    return ok({"report": service.create(user, body)})


@router.get("/{report_id}", response_model=ReportDetailResponse, responses=ERRORS)
def get_report(report_id: ReportId, viewer: dict | None = Depends(get_optional_user),
               service: ReportService = Depends(get_report_service)):
    return ok({"report": service.get(report_id, viewer)})


@router.patch("/{report_id}", response_model=ReportDetailResponse, responses=ERRORS)
def update_report(report_id: ReportId, body: ReportUpdate, user: dict = Depends(get_current_user),
                  service: ReportService = Depends(get_report_service)):
    """Edit your own open report. Send only the fields to change."""
    return ok({"report": service.update(user, report_id, body)})


@router.post("/{report_id}/status", response_model=ReportDetailResponse, responses=ERRORS)
def change_status(report_id: ReportId, body: StatusChange, user: dict = Depends(get_current_user),
                  service: ReportService = Depends(get_report_service)):
    """Mark your report resolved or closed, or reopen a closed one."""
    return ok({"report": service.change_status(user, report_id, body.status)})


@router.post("/{report_id}/photo", response_model=ReportDetailResponse, responses=ERRORS)
def upload_photo(report_id: ReportId, request: Request, file: UploadFile = File(...),
                 user: dict = Depends(get_current_user), service: ReportService = Depends(get_report_service)):
    """Upload (or replace) the photo of your own report. The image is validated, cleaned and re-saved as a JPEG."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_UPLOAD_BYTES + 64 * 1024:  # refuse obviously huge uploads early
        raise InvalidPhoto("The photo is too large.", 413)
    data = file.file.read(MAX_UPLOAD_BYTES + 1)  # never read more than the limit plus one byte
    return ok({"report": service.set_photo(user, report_id, data)})


@router.delete("/{report_id}/photo", response_model=ReportDetailResponse, responses=ERRORS)
def remove_photo(report_id: ReportId, user: dict = Depends(get_current_user), service: ReportService = Depends(get_report_service)):
    return ok({"report": service.remove_photo(user, report_id)})


@router.get("/{report_id}/photo", responses={**ERRORS, 200: {"content": {"image/jpeg": {}}}})
def get_photo(report_id: ReportId, viewer: dict | None = Depends(get_optional_user),
              service: ReportService = Depends(get_report_service)):
    """The photo file. Served only through this route, always as a JPEG, never as something executable."""
    path = service.photo_file(report_id, viewer)
    return FileResponse(path, media_type="image/jpeg",
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=300"})
