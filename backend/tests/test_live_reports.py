"""END-TO-END report tests against a real MySQL. BLOCKED/SKIPPED until the database is set up and migrations 001 and
002 are applied (docs/PROJECT_AUDIT.md, known issues K1 to K3). They remove the accounts and reports they create."""
import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient

from conftest import CSRF_HEADERS
from core.config import load_settings
from main import create_app

pytestmark = pytest.mark.live_db
BODY = {"report_type": "lost", "title": "Live test calculator", "category": "Electronics",
        "description": "Blue scientific calculator with a scratch.", "location": "Library", "event_date": date.today().isoformat()}


@pytest.fixture
def live(live_database, tmp_path):
    with live_database.connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name IN ('sessions', 'reports')")
        if cur.fetchone()[0] < 2:
            pytest.skip("migrations 001 and 002 have not been applied yet")
    settings = load_settings()
    from dataclasses import replace
    app = create_app(replace(settings, upload_dir=tmp_path / "photos"), database=live_database)
    emails: list[str] = []

    def browser():
        email = f"live-{uuid.uuid4().hex[:10]}@example.test"
        emails.append(email)
        c = TestClient(app, headers=CSRF_HEADERS)
        assert c.post("/api/auth/register", json={"display_name": "Live", "email": email, "password": "a-good-password"}).status_code == 201
        return c
    yield browser
    with live_database.transaction() as conn:
        cur = conn.cursor()
        for e in emails:
            cur.execute("DELETE FROM reports WHERE user_id = (SELECT id FROM users WHERE email = %s)", (e,))
            cur.execute("DELETE FROM users WHERE email = %s", (e,))


def test_create_list_search_filter_detail(live):
    a = live()
    marker = uuid.uuid4().hex[:8]
    created = a.post("/api/reports", json={**BODY, "title": f"Calculator {marker}"})
    assert created.status_code == 201
    rid = created.json()["data"]["report"]["id"]
    anon = TestClient(a.app, headers=CSRF_HEADERS)
    assert anon.get("/api/reports", params={"q": marker}).json()["data"]["total"] == 1
    assert anon.get("/api/reports", params={"q": marker, "type": "found"}).json()["data"]["total"] == 0
    assert anon.get("/api/reports", params={"q": "100%_" + marker}).json()["data"]["total"] == 0   # wildcards are literal
    assert anon.get(f"/api/reports/{rid}").json()["data"]["report"]["title"] == f"Calculator {marker}"


def test_ownership_and_status_flow_in_the_database(live):
    a, b = live(), live()
    rid = a.post("/api/reports", json=BODY).json()["data"]["report"]["id"]
    assert b.patch(f"/api/reports/{rid}", json={"title": "Hijacked title"}).status_code == 403
    assert a.patch(f"/api/reports/{rid}", json={"title": "Edited title"}).json()["data"]["report"]["title"] == "Edited title"
    assert a.post(f"/api/reports/{rid}/status", json={"status": "resolved"}).json()["data"]["report"]["resolved_at"]
    assert a.post(f"/api/reports/{rid}/status", json={"status": "open"}).status_code == 409
    assert b.get("/api/reports/mine").json()["data"]["total"] == 0 and a.get("/api/reports/mine").json()["data"]["total"] == 1
