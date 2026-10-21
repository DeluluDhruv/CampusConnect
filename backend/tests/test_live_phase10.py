"""END-TO-END tests against a real MySQL for the Phase 10 features: persistence across app restarts, the verification question,
contact reveal after approval, match suggestions (real SQL) and two simultaneous claim reviews.
Needs migrations 001 to 003 applied. Skipped if MySQL or backend/.env is unavailable. Each test deletes the accounts, reports and
claims it created (only rows made by this test, found through its own random e-mail addresses)."""
import threading
import uuid
from dataclasses import replace
from datetime import date

import pytest
from fastapi.testclient import TestClient

from conftest import CSRF_HEADERS
from core.config import load_settings
from main import create_app

pytestmark = pytest.mark.live_db
TAG = "zq-live-phase10"
FOUND = {"report_type": "found", "title": f"{TAG} calculator", "category": "Electronics", "description": f"{TAG} blue scientific calculator corner cracked",
         "location": "Library", "event_date": date.today().isoformat(), "private_verification_detail": "red sticker inside lid",
         "verification_question": "What is stuck inside the lid?"}
LOST = {"report_type": "lost", "title": f"{TAG} calculator lost", "category": "Electronics", "description": f"{TAG} blue scientific calculator cracked corner",
        "location": "Library", "event_date": date.today().isoformat()}
MESSAGE = {"message": "There is a red sticker inside the lid."}


@pytest.fixture
def live(live_database, tmp_path):
    with live_database.connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = 'reports' AND column_name = 'verification_question'")
        if cur.fetchone()[0] < 1:
            pytest.skip("migration 003 has not been applied yet")
    settings = replace(load_settings(), upload_dir=tmp_path / "photos")
    emails: dict[str, str] = {}

    def app():
        return create_app(settings, database=live_database)

    def browser(a=None, *, name="Live"):
        email = f"live-{uuid.uuid4().hex[:10]}@example.test"
        c = TestClient(a or app(), headers=CSRF_HEADERS)
        assert c.post("/api/auth/register", json={"display_name": name, "email": email, "password": "a-good-password"}).status_code == 201
        emails[name + str(len(emails))] = email
        c.email = email
        return c
    browser.app = app
    yield browser
    with live_database.transaction() as conn:
        cur = conn.cursor()
        for e in emails.values():
            cur.execute("DELETE FROM claims WHERE claimant_id = (SELECT id FROM users WHERE email = %s) "
                        "OR report_id IN (SELECT id FROM reports WHERE user_id = (SELECT id FROM users WHERE email = %s))", (e, e))
            cur.execute("DELETE FROM reports WHERE user_id = (SELECT id FROM users WHERE email = %s)", (e,))
            cur.execute("DELETE FROM users WHERE email = %s", (e,))


def test_data_survives_a_new_app_instance_and_a_fresh_login(live):
    first = live.app()
    owner = live(first)
    rid = owner.post("/api/reports", json=FOUND).json()["data"]["report"]["id"]
    # a brand-new application object (like a server restart) and a brand-new browser that logs in again
    second = TestClient(live.app(), headers=CSRF_HEADERS)
    assert second.post("/api/auth/login", json={"email": owner.email, "password": "a-good-password"}).status_code == 200
    got = second.get(f"/api/reports/{rid}").json()["data"]["report"]
    assert got["title"] == FOUND["title"] and got["is_owner"] is True and got["verification_question"] == FOUND["verification_question"]


def test_verification_question_is_public_and_the_answer_is_private(live):
    owner, other = live(), live()
    rid = owner.post("/api/reports", json=FOUND).json()["data"]["report"]["id"]
    seen = other.get(f"/api/reports/{rid}").json()["data"]["report"]
    assert seen["verification_question"] == FOUND["verification_question"] and seen.get("private_verification_detail") is None
    assert "red sticker" not in other.get(f"/api/reports/{rid}").text and "red sticker" not in other.get("/api/reports").text
    assert owner.get(f"/api/reports/{rid}").json()["data"]["report"]["private_verification_detail"] == "red sticker inside lid"
    bad = owner.post("/api/reports", json={**FOUND, "verification_question": "Is the red sticker inside lid there?"})
    assert bad.status_code == 422                                                   # question may not contain the answer


def test_contact_is_saved_and_revealed_only_after_approval(live):
    owner, asha, ben, eve = live(name="Olivia"), live(name="Asha"), live(name="Ben"), live(name="Eve")
    assert owner.put("/api/account/contact", json={"contact_info": "olivia: hostel desk"}).status_code == 200
    assert asha.put("/api/account/contact", json={"contact_info": "asha: WhatsApp group"}).status_code == 200
    assert asha.get("/api/account/contact").json()["data"]["contact_info"] == "asha: WhatsApp group"
    rid = owner.post("/api/reports", json=FOUND).json()["data"]["report"]["id"]
    a = asha.post(f"/api/reports/{rid}/claims", json=MESSAGE).json()["data"]["claim"]
    b = ben.post(f"/api/reports/{rid}/claims", json=MESSAGE).json()["data"]["claim"]
    assert a["counterparty"] is None                                                # pending: nothing revealed
    assert "hostel desk" not in asha.get(f"/api/claims/{a['id']}").text
    approved = owner.post(f"/api/claims/{a['id']}/review", json={"decision": "approve"}).json()["data"]["claim"]
    assert approved["counterparty"] == {"display_name": "Asha", "contact_info": "asha: WhatsApp group"}
    assert asha.get(f"/api/claims/{a['id']}").json()["data"]["claim"]["counterparty"] == {"display_name": "Olivia", "contact_info": "olivia: hostel desk"}
    rejected = ben.get(f"/api/claims/{b['id']}")                                    # auto-rejected: nothing revealed
    assert rejected.json()["data"]["claim"]["status"] == "rejected" and "hostel desk" not in rejected.text
    assert eve.get(f"/api/claims/{a['id']}").status_code == 404
    assert owner.put("/api/account/contact", json={"contact_info": None}).json()["data"]["contact_info"] is None


def test_suggestions_run_real_sql_and_change_nothing(live, live_database):
    owner, finder = live(name="Owner"), live(name="Finder")
    lost = owner.post("/api/reports", json=LOST).json()["data"]["report"]["id"]
    found = finder.post("/api/reports", json=FOUND).json()["data"]["report"]["id"]
    r = owner.get(f"/api/reports/{lost}/suggestions")
    assert r.status_code == 200
    data = r.json()["data"]
    ids = [s["id"] for s in data["suggestions"]]
    assert found in ids and data["suggestions"][ids.index(found)]["similarity"] > 0
    assert "red sticker" not in r.text and "private_verification_detail" not in r.text
    assert finder.get(f"/api/reports/{lost}/suggestions").status_code == 403
    assert owner.get(f"/api/reports/{lost}").json()["data"]["report"]["status"] == "open"
    assert finder.get(f"/api/reports/{found}").json()["data"]["report"]["status"] == "open"
    with live_database.connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM claims WHERE report_id = %s", (found,))
        assert cur.fetchone()[0] == 0                                               # a score never creates a claim


def test_two_simultaneous_approvals_only_one_wins(live):
    owner, asha, ben = live(), live(), live()
    rid = owner.post("/api/reports", json=FOUND).json()["data"]["report"]["id"]
    a = asha.post(f"/api/reports/{rid}/claims", json=MESSAGE).json()["data"]["claim"]["id"]
    b = ben.post(f"/api/reports/{rid}/claims", json=MESSAGE).json()["data"]["claim"]["id"]
    results = []

    def approve(cid):
        results.append(owner_clone.post(f"/api/claims/{cid}/review", json={"decision": "approve"}).status_code)
    owner_clone = TestClient(live.app(), headers=CSRF_HEADERS)
    assert owner_clone.post("/api/auth/login", json={"email": owner.email, "password": "a-good-password"}).status_code == 200
    threads = [threading.Thread(target=approve, args=(c,)) for c in (a, b)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == [200, 409]
    final = sorted([asha.get(f"/api/claims/{a}").json()["data"]["claim"]["status"], ben.get(f"/api/claims/{b}").json()["data"]["claim"]["status"]])
    assert final == ["approved", "rejected"]
    assert owner.get(f"/api/reports/{rid}").json()["data"]["report"]["status"] == "resolved"
