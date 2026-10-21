import pytest
from fastapi.testclient import TestClient

from core.config import Settings, load_environment, load_settings
from db.connection import Database, DatabaseUnavailable
from main import create_app

TEST_ORIGIN = "http://localhost:5173"
CSRF_HEADERS = {"X-Requested-With": "CampusConnect"}  # what the real frontend always sends


def make_settings(db=None, error="Missing database settings: DB_HOST. Copy backend/.env.example to backend/.env and fill it in.", **extra):
    return Settings(app_env="test", cors_origins=(TEST_ORIGIN,), db=db, db_error=None if db else error, **extra)


@pytest.fixture
def client():
    """App with NO database configured: needs no MySQL. Sends the CSRF header like our frontend does."""
    return TestClient(create_app(make_settings()), headers=CSRF_HEADERS)


@pytest.fixture
def raw_client():
    """Same app, but sends NO custom headers (like a stranger's website or script would)."""
    return TestClient(create_app(make_settings()))


class FakeDb:
    """Stand-in for Database so API tests never need MySQL."""

    def __init__(self, fail=False):
        self.fail = fail

    def ping(self):
        if self.fail:
            raise DatabaseUnavailable()


@pytest.fixture
def make_client():
    def _make(database):
        return TestClient(create_app(make_settings(), database=database), headers=CSRF_HEADERS)
    return _make


@pytest.fixture(scope="session")
def live_database():
    """A real Database built from backend/.env. Tests using it are skipped if MySQL/.env is unavailable."""
    load_environment()
    settings = load_settings()
    if settings.db is None:
        pytest.skip(f"live database tests skipped: {settings.db_error}")
    db = Database(settings.db)
    try:
        db.ping()
    except DatabaseUnavailable:
        pytest.skip("live database tests skipped: cannot connect to MySQL with backend/.env")
    return db
