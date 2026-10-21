"""END-TO-END auth against a real MySQL. BLOCKED/SKIPPED until the database is set up and BOTH migrations
(001 and 002) are applied. They remove the accounts they create.
"""
import uuid

import pytest
from fastapi.testclient import TestClient

from conftest import CSRF_HEADERS
from core.config import load_settings
from main import create_app

pytestmark = pytest.mark.live_db


@pytest.fixture
def live_api(live_database):
    with live_database.connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name = 'sessions'")
        if cur.fetchone()[0] == 0:
            pytest.skip("migration 002 (sessions table) has not been applied yet")
    emails: list[str] = []
    yield TestClient(create_app(load_settings(), database=live_database), headers=CSRF_HEADERS), emails
    with live_database.transaction() as conn:  # remove only the accounts this test created
        cur = conn.cursor()
        for e in emails:
            cur.execute("DELETE FROM users WHERE email = %s", (e,))  # their sessions go too (ON DELETE CASCADE)


def test_register_login_me_logout_duplicate(live_api):
    api, emails = live_api
    email = f"live-{uuid.uuid4().hex[:10]}@example.test"
    emails.append(email)
    body = {"display_name": "Live Test", "email": email, "password": "a-good-password"}
    assert api.post("/api/auth/register", json=body).status_code == 201
    assert api.get("/api/auth/me").json()["data"]["user"]["email"] == email
    assert api.post("/api/auth/register", json=body).status_code == 409
    assert api.post("/api/auth/logout").status_code == 200 and api.get("/api/auth/me").status_code == 401
    assert api.post("/api/auth/login", json={"email": email, "password": "wrong-password"}).status_code == 401
    assert api.post("/api/auth/login", json={"email": email, "password": body["password"]}).status_code == 200
    assert api.get("/api/auth/me").status_code == 200
