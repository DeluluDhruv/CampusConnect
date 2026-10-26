from fastapi import APIRouter, Depends, Request, Response

from api.deps import get_auth_service, get_current_user, get_session_token
from core.errors import ok
from core.security import SESSION_COOKIE
from schemas.auth import LoginRequest, LogoutResponse, RegisterRequest, UserResponse
from schemas.common import ErrorResponse
from services.auth_service import AuthService

router = APIRouter(prefix="/api/auth", tags=["auth"])

ERRORS = {401: {"model": ErrorResponse}, 409: {"model": ErrorResponse}, 503: {"model": ErrorResponse}}


def _set_cookie(request: Request, response: Response, token: str) -> None:
    s = request.app.state.settings
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=s.session_lifetime_hours * 3600,
        path="/",
        httponly=True,
        samesite="lax",
        secure=s.cookie_secure,
    )


@router.post("/register", response_model=UserResponse, status_code=201, responses=ERRORS)
def register(
    body: RegisterRequest, request: Request, response: Response, service: AuthService = Depends(get_auth_service)
):
    user, token = service.register(display_name=body.display_name, email=body.email, password=body.password)
    _set_cookie(request, response, token)
    return ok({"user": user})


@router.post("/login", response_model=UserResponse, responses=ERRORS)
def login(body: LoginRequest, request: Request, response: Response, service: AuthService = Depends(get_auth_service)):
    user, token = service.login(email=body.email, password=body.password)
    _set_cookie(request, response, token)
    return ok({"user": user})


@router.post("/logout", response_model=LogoutResponse, responses=ERRORS)
def logout(
    request: Request,
    response: Response,
    token: str | None = Depends(get_session_token),
    service: AuthService = Depends(get_auth_service),
):
    service.logout(token)
    s = request.app.state.settings
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax", secure=s.cookie_secure)
    return ok({"logged_out": True})


@router.get("/me", response_model=UserResponse, responses=ERRORS)
def me(user: dict = Depends(get_current_user)):
    return ok({"user": user})
