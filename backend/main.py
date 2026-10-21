"""CampusConnect API entry point. Run from the backend folder:  uvicorn main:app --reload"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api import account, auth, claims, health, reports, suggestions
from core.config import APP_VERSION, Settings, load_environment, load_settings
from core.csrf import make_csrf_middleware
from core.errors import register_error_handlers
from db.connection import Database


def create_app(settings: Settings | None = None, database: Database | None = None) -> FastAPI:
    """Build the app. Tests pass their own settings/database; normal runs read backend/.env."""
    if settings is None:
        load_environment()
        settings = load_settings()

    app = FastAPI(title="CampusConnect API", version=APP_VERSION)
    app.state.settings = settings
    app.state.db = database or Database(settings.db, settings.db_error)

    # Order matters: middleware added LAST is the outermost. CSRF is added first (inner) so that CORS headers
    # are still attached to its refusals.
    app.middleware("http")(make_csrf_middleware(settings.cors_origins))

    # CORS: only the frontend's own address may call the API from a browser.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,  # needed later for session cookies
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-Requested-With"],
    )
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(reports.router)
    app.include_router(claims.router)
    app.include_router(account.router)
    app.include_router(suggestions.router)
    return app


app = create_app()
