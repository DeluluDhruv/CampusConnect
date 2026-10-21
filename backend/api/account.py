from fastapi import APIRouter, Depends

from api.deps import get_account_service, get_current_user
from core.errors import ok
from schemas.account import ContactResponse, ContactUpdate
from schemas.common import ErrorResponse
from services.account_service import AccountService

router = APIRouter(prefix="/api/account", tags=["account"])
ERRORS = {401: {"model": ErrorResponse}, 422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}}


@router.get("/contact", response_model=ContactResponse, responses=ERRORS)
def get_contact(user: dict = Depends(get_current_user), service: AccountService = Depends(get_account_service)):
    """My own hand-over contact. Private: nobody else can read it here."""
    return ok(service.get_contact(user))


@router.put("/contact", response_model=ContactResponse, responses=ERRORS)
def set_contact(body: ContactUpdate, user: dict = Depends(get_current_user), service: AccountService = Depends(get_account_service)):
    """Set (or clear, with null) my contact. It is shared only with the other party of a claim that has been APPROVED."""
    return ok(service.set_contact(user, body))
