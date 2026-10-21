"""CSRF protection for cookie-based login.

CSRF = another website tricks a logged-in user's browser into sending a request to our API. Browsers attach
cookies automatically, so the cookie alone proves nothing about WHICH site made the request. Three layers:
  1. The session cookie is SameSite=Lax (browsers do not send it on cross-site POSTs).
  2. A browser always sends an Origin header on cross-site POSTs; if it is not one of our frontend origins we refuse.
  3. Every state-changing request must carry the header  X-Requested-With: CampusConnect.  A web page on another
     site cannot add custom headers without our permission (CORS), and our CORS only allows our own frontend.
"""
from fastapi import Request
from fastapi.responses import JSONResponse

CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "CampusConnect"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def make_csrf_middleware(allowed_origins: tuple[str, ...]):
    async def csrf_guard(request: Request, call_next):
        if request.method not in SAFE_METHODS and request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            if origin is not None and origin not in allowed_origins:
                return _refuse()
            if request.headers.get(CSRF_HEADER) != CSRF_VALUE:
                return _refuse()
        return await call_next(request)

    return csrf_guard


def _refuse() -> JSONResponse:
    return JSONResponse(status_code=403, content={"ok": False, "error": {
        "code": "csrf_rejected", "message": "This request was blocked for your safety. Reload the page and try again."}})
