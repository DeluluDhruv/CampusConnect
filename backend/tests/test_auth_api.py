"""HTTP-level tests of the auth routes. The database layer is replaced by an in-memory TEST DOUBLE (fakes.py)
through FastAPI's dependency override. These tests check routes, cookies and error handling, NOT MySQL.
"""
import pytest
from fastapi.testclient import TestClient

from api.deps import get_auth_service
from conftest import CSRF_HEADERS, make_settings
from core.security import SESSION_COOKIE
from db.connection import DatabaseUnavailable
from fakes import make_service
from main import create_app

GOOD = {"display_name": "Asha", "email": "Asha@Example.test", "password": "a-good-password"}


@pytest.fixture
def parts():
    service, store, clock = make_service()
    return service, store, clock


@pytest.fixture
def api(parts):
    service, _, _ = parts
    app = create_app(make_settings())
    app.dependency_overrides[get_auth_service] = lambda: service
    return TestClient(app, headers=CSRF_HEADERS)


def test_register_creates_account_and_logs_in(api):
    r = api.post("/api/auth/register", json=GOOD)
    assert r.status_code == 201
    user = r.json()["data"]["user"]
    assert user == {"id": 1, "email": "asha@example.test", "display_name": "Asha", "role": "student"}  # email is normalised
    assert api.get("/api/auth/me").json()["data"]["user"]["id"] == 1


def test_responses_never_contain_password_or_hash(api):
    body = api.post("/api/auth/register", json=GOOD).text
    assert "password" not in body.lower() and "argon2" not in body


def test_session_cookie_is_http_only_lax_and_scoped(api):
    cookie = api.post("/api/auth/register", json=GOOD).headers["set-cookie"].lower()
    assert f"{SESSION_COOKIE}=" in cookie and "httponly" in cookie and "samesite=lax" in cookie and "path=/" in cookie
    assert "max-age=604800" in cookie  # 7 days
    assert "secure" not in cookie.replace("httponly", "")  # not in development over http


def test_cookie_is_secure_when_configured(parts):
    service, _, _ = parts
    app = create_app(make_settings(cookie_secure=True))
    app.dependency_overrides[get_auth_service] = lambda: service
    cookie = TestClient(app, headers=CSRF_HEADERS).post("/api/auth/register", json=GOOD).headers["set-cookie"].lower()
    assert "secure" in cookie


def test_duplicate_registration_is_a_clear_409(api):
    api.post("/api/auth/register", json=GOOD)
    r = api.post("/api/auth/register", json={**GOOD, "email": "asha@example.test"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_taken"


@pytest.mark.parametrize("patch,field", [
    ({"password": "short"}, "password"), ({"password": "x" * 129}, "password"), ({"email": "not-an-email"}, "email"),
    ({"display_name": "   "}, "display_name"), ({"display_name": "n" * 101}, "display_name"),
])
def test_registration_validation(api, patch, field):
    r = api.post("/api/auth/register", json={**GOOD, **patch})
    assert r.status_code == 422
    fields = {f["field"]: f["message"] for f in r.json()["error"]["fields"]}
    assert field in fields and "Value error" not in fields[field]


def test_client_cannot_choose_role_or_id(api):
    r = api.post("/api/auth/register", json={**GOOD, "role": "admin", "id": 99})
    assert r.status_code == 422  # unexpected fields are refused, not silently ignored


def test_missing_fields_are_validation_errors(api):
    assert api.post("/api/auth/register", json={}).status_code == 422
    assert api.post("/api/auth/login", json={"email": "a@b.test"}).status_code == 422


def test_login_success_and_me(api):
    api.post("/api/auth/register", json=GOOD)
    api.post("/api/auth/logout")
    r = api.post("/api/auth/login", json={"email": " ASHA@example.test ", "password": GOOD["password"]})
    assert r.status_code == 200 and r.json()["data"]["user"]["display_name"] == "Asha"
    assert api.get("/api/auth/me").status_code == 200


def test_login_with_wrong_password_is_401_and_sets_no_cookie(api):
    api.post("/api/auth/register", json=GOOD)
    api.post("/api/auth/logout")
    r = api.post("/api/auth/login", json={"email": GOOD["email"], "password": "nope-nope-nope"})
    assert r.status_code == 401 and r.json()["error"] == {"code": "invalid_credentials", "message": "Incorrect email or password."}
    assert "set-cookie" not in r.headers


def test_me_requires_login(api):
    r = api.get("/api/auth/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "not_authenticated"


def test_forged_cookie_is_rejected(api):
    api.cookies.set(SESSION_COOKIE, "forged-token-value")
    assert api.get("/api/auth/me").status_code == 401


def test_logout_clears_cookie_and_ends_session(api, parts):
    _, store, _ = parts
    api.post("/api/auth/register", json=GOOD)
    token = api.cookies.get(SESSION_COOKIE)
    r = api.post("/api/auth/logout")
    assert r.status_code == 200 and r.json() == {"ok": True, "data": {"logged_out": True}}
    assert 'max-age=0' in r.headers["set-cookie"].lower() or "expires=" in r.headers["set-cookie"].lower()
    assert store.sessions == {}
    api.cookies.set(SESSION_COOKIE, token)  # an attacker who kept a copy of the old cookie
    assert api.get("/api/auth/me").status_code == 401


def test_logout_when_not_logged_in_is_fine(api):
    assert api.post("/api/auth/logout").status_code == 200


def test_session_expiry_over_http(api, parts):
    _, _, clock = parts
    api.post("/api/auth/register", json=GOOD)
    clock.advance(days=8)
    assert api.get("/api/auth/me").status_code == 401


def test_two_browsers_are_independent(parts):
    service, _, _ = parts
    app = create_app(make_settings())
    app.dependency_overrides[get_auth_service] = lambda: service
    a, b = TestClient(app, headers=CSRF_HEADERS), TestClient(app, headers=CSRF_HEADERS)
    a.post("/api/auth/register", json=GOOD)
    b.post("/api/auth/register", json={**GOOD, "email": "ben@example.test", "display_name": "Ben"})
    assert a.get("/api/auth/me").json()["data"]["user"]["display_name"] == "Asha"
    assert b.get("/api/auth/me").json()["data"]["user"]["display_name"] == "Ben"
    a.post("/api/auth/logout")
    assert a.get("/api/auth/me").status_code == 401 and b.get("/api/auth/me").status_code == 200


def test_database_outage_gives_a_friendly_503(parts):
    class Broken:
        def get_user_by_email(self, email):
            raise DatabaseUnavailable()
    service, _, _ = parts
    service.store = Broken()
    app = create_app(make_settings())
    app.dependency_overrides[get_auth_service] = lambda: service
    r = TestClient(app, headers=CSRF_HEADERS).post("/api/auth/login", json={"email": "a@b.test", "password": "x"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "database_unavailable"


def test_without_a_database_nothing_pretends_to_work(client):
    """The real dependency chain with no database configured must fail safely, never succeed."""
    for call in (lambda: client.post("/api/auth/register", json=GOOD),
                 lambda: client.post("/api/auth/login", json={"email": "a@b.test", "password": "x"})):
        r = call()
        assert r.status_code == 503 and r.json()["error"]["code"] == "database_unavailable"
        assert "set-cookie" not in r.headers


def test_me_without_cookie_never_touches_the_database(client):
    assert client.get("/api/auth/me").status_code == 401  # 401, not 503
