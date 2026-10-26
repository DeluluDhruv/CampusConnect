from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from conftest import TEST_ORIGIN, FakeDb
from core.config import APP_VERSION


def test_app_starts_without_database_config(client):
    assert client.get("/api/health").status_code == 200


def test_health_response_shape(client):
    body = client.get("/api/health").json()
    assert body == {"ok": True, "data": {"status": "running", "service": "campusconnect-api", "version": APP_VERSION}}


def test_db_health_connected(make_client):
    r = make_client(FakeDb()).get("/api/health/db")
    assert r.status_code == 200 and r.json() == {"ok": True, "data": {"database": "connected"}}


def test_db_health_when_database_fails(make_client):
    r = make_client(FakeDb(fail=True)).get("/api/health/db")
    assert r.status_code == 503
    assert r.json() == {
        "ok": False,
        "error": {"code": "database_unavailable", "message": "The database is currently unavailable."},
    }


def test_db_health_when_not_configured(client):
    r = client.get("/api/health/db")
    assert r.status_code == 503 and r.json()["error"]["code"] == "database_unavailable"
    assert "not configured" in r.json()["error"]["message"]


def test_unknown_route_uses_error_envelope(client):
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.json() == {"ok": False, "error": {"code": "http_error", "message": "Not found."}}


def test_wrong_method_uses_error_envelope(client):
    r = client.post("/api/health")
    assert r.status_code == 405 and r.json()["ok"] is False


def test_validation_errors_are_consistent_and_do_not_echo_input(client):
    class Body(BaseModel):
        title: str = Field(min_length=3)

    router = APIRouter()

    @router.post("/api/_test")
    def _t(body: Body):
        return {"ok": True}

    client.app.include_router(router)
    r = client.post("/api/_test", json={"title": "zq"})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "validation_error" and err["fields"][0]["field"] == "title"
    assert "zq" not in r.text


def test_unexpected_errors_are_hidden(client):
    router = APIRouter()

    @router.get("/api/_boom")
    def _boom():
        raise RuntimeError("password=hunter2 host=10.0.0.5")

    client.app.include_router(router)
    r = TestClient(client.app, raise_server_exceptions=False).get("/api/_boom")
    assert r.status_code == 500
    assert r.json() == {
        "ok": False,
        "error": {"code": "internal_error", "message": "Something went wrong on our side."},
    }
    assert "hunter2" not in r.text


def test_cors_allows_the_frontend_origin(client):
    r = client.options("/api/health", headers={"Origin": TEST_ORIGIN, "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") == TEST_ORIGIN
    assert r.headers.get("access-control-allow-credentials") == "true"


def test_cors_rejects_other_origins(client):
    r = client.options(
        "/api/health", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"}
    )
    assert "access-control-allow-origin" not in r.headers
    r2 = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r2.headers
