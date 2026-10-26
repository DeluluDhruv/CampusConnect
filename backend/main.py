from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api import account, auth, claims, health, reports, suggestions
from core.config import APP_VERSION, Settings, load_environment, load_settings
from core.csrf import make_csrf_middleware
from core.errors import register_error_handlers
from db.connection import Database


def create_app(settings: Settings | None = None, database: Database | None = None) -> FastAPI:
    if settings is None:
        load_environment()
        settings = load_settings()

    app = FastAPI(title="CampusConnect API", version=APP_VERSION)
    app.state.settings = settings
    app.state.db = database or Database(settings.db, settings.db_error)

    app.middleware("http")(make_csrf_middleware(settings.cors_origins))

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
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
