"""END-TO-END claim tests against a real MySQL. BLOCKED/SKIPPED until the database is set up and migrations 001 and 002
are applied (docs/PROJECT_AUDIT.md, known issues K1 to K3). They remove the accounts, reports and claims they create.
These are also where real concurrency (two reviews at once) should be examined once MySQL is available."""
import uuid
from dataclasses import replace
from datetime import date

import pytest
from fastapi.testclient import TestClient

from conftest import CSRF_HEADERS
from core.config import load_settings
from main import create_app

pytestmark = pytest.mark.live_db
FOUND = {"report_type": "found", "title": "Live test calculator", "category": "Electronics", "description": "Blue scientific calculator.",
         "location": "Library", "event_date": date.today().isoformat(), "private_verification_detail": "Sticker colour"}
MESSAGE = {"message": "It has a red sticker on the back."}


@pytest.fixture
def live(live_database, tmp_path):
    with live_database.connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name IN ('sessions', 'reports', 'claims')")
        if cur.fetchone()[0] < 3:
            pytest.skip("migrations 001 and 002 have not been applied yet")
    app = create_app(replace(load_settings(), upload_dir=tmp_path / "photos"), database=live_database)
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
            cur.execute("DELETE FROM claims WHERE claimant_id = (SELECT id FROM users WHERE email = %s) "
                        "OR report_id IN (SELECT id FROM reports WHERE user_id = (SELECT id FROM users WHERE email = %s))", (e, e))
            cur.execute("DELETE FROM reports WHERE user_id = (SELECT id FROM users WHERE email = %s)", (e,))
            cur.execute("DELETE FROM users WHERE email = %s", (e,))


def test_claim_lifecycle_in_the_database(live):
    owner, asha, ben, eve = live(), live(), live(), live()
    rid = owner.post("/api/reports", json=FOUND).json()["data"]["report"]["id"]
    assert owner.post(f"/api/reports/{rid}/claims", json=MESSAGE).status_code == 403          # own report
    a = asha.post(f"/api/reports/{rid}/claims", json=MESSAGE)
    assert a.status_code == 201 and owner.get(f"/api/reports/{rid}").json()["data"]["report"]["status"] == "claim_pending"
    assert asha.post(f"/api/reports/{rid}/claims", json=MESSAGE).status_code == 409           # duplicate
    b = ben.post(f"/api/reports/{rid}/claims", json=MESSAGE).json()["data"]["claim"]["id"]
    aid = a.json()["data"]["claim"]["id"]
    assert eve.get(f"/api/claims/{aid}").status_code == 404 and asha.post(f"/api/claims/{aid}/review", json={"decision": "approve"}).status_code == 403
    assert owner.post(f"/api/claims/{aid}/review", json={"decision": "approve"}).json()["data"]["claim"]["status"] == "approved"
    assert owner.get(f"/api/reports/{rid}").json()["data"]["report"]["status"] == "resolved"
    assert ben.get(f"/api/claims/{b}").json()["data"]["claim"]["status"] == "rejected"
    assert owner.post(f"/api/claims/{aid}/review", json={"decision": "reject"}).status_code == 409
    assert eve.post(f"/api/reports/{rid}/claims", json=MESSAGE).status_code == 409
