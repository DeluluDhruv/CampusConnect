"""Shared FastAPI dependencies. Routes ask for what they need; tests can swap these out."""
from datetime import timedelta

from fastapi import Depends, Request

from core.security import SESSION_COOKIE
from repositories.account_store import MySQLAccountStore
from repositories.auth_store import MySQLAuthStore
from repositories.claim_store import MySQLClaimStore
from repositories.report_store import MySQLReportStore
from services.account_service import AccountService
from services.auth_service import AuthService, NotAuthenticated
from services.claim_service import ClaimService
from services.matching_service import MatchingService
from services.photo_service import PhotoStorage
from services.report_service import ReportService


def get_auth_service(request: Request) -> AuthService:
    settings = request.app.state.settings
    return AuthService(MySQLAuthStore(request.app.state.db), lifetime=timedelta(hours=settings.session_lifetime_hours))


def get_session_token(request: Request) -> str | None:
    return request.cookies.get(SESSION_COOKIE)


def get_current_user(token: str | None = Depends(get_session_token), service: AuthService = Depends(get_auth_service)) -> dict:
    """Use this on any route that needs a logged-in user. Raises 401 otherwise.
    The user comes from the verified session, never from an id the browser sends."""
    return service.user_for_token(token)


def get_optional_user(token: str | None = Depends(get_session_token), service: AuthService = Depends(get_auth_service)) -> dict | None:
    """For public pages that look slightly different for a logged-in user: None when nobody is logged in."""
    if not token:
        return None
    try:
        return service.user_for_token(token)
    except NotAuthenticated:
        return None


def get_report_service(request: Request) -> ReportService:
    return ReportService(MySQLReportStore(request.app.state.db), PhotoStorage(request.app.state.settings.upload_dir))


def get_claim_service(request: Request) -> ClaimService:
    db = request.app.state.db
    return ClaimService(MySQLClaimStore(db), MySQLReportStore(db))


def get_account_service(request: Request) -> AccountService:
    return AccountService(MySQLAccountStore(request.app.state.db))


def get_matching_service(request: Request) -> MatchingService:
    return MatchingService(MySQLReportStore(request.app.state.db))
