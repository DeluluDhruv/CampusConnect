"""HTTP-level tests of the claim routes. Authentication, reports and claims are in-memory TEST DOUBLES (fakes.py)
injected through dependency overrides. They check routing, validation, authorization and error handling, NOT MySQL."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from api.deps import get_auth_service, get_claim_service, get_report_service
from conftest import CSRF_HEADERS, make_settings
from db.connection import DatabaseUnavailable
from fakes import FakeClaimStore, FakeReportStore, make_service
from main import create_app
from services.claim_service import ClaimService
from services.photo_service import PhotoStorage
from services.report_service import ReportService

TODAY = date.today().isoformat()
FOUND = {"report_type": "found", "title": "Blue calculator", "category": "Electronics", "description": "Blue scientific calculator.",
         "location": "Library", "event_date": TODAY, "private_verification_detail": "Sticker colour is red"}
LOST = {k: v for k, v in FOUND.items() if k != "private_verification_detail"} | {"report_type": "lost"}
MESSAGE = {"message": "It has a red sticker on the back."}
ACCOUNTS = {n: {"display_name": n.title(), "email": f"{n}@example.test", "password": "a-good-password"} for n in ("olivia", "asha", "ben", "eve")}


class Names:
    def __init__(self, users):
        self.users = users

    def __getitem__(self, user_id):
        return self.users[user_id]["display_name"]


@pytest.fixture
def world(tmp_path):
    auth, auth_store, _ = make_service()
    report_store = FakeReportStore()
    reports = ReportService(report_store, PhotoStorage(tmp_path))
    claim_store = FakeClaimStore(report_store, Names(auth_store.users))
    claims = ClaimService(claim_store, report_store)
    app = create_app(make_settings())
    app.dependency_overrides[get_auth_service] = lambda: auth
    app.dependency_overrides[get_report_service] = lambda: reports
    app.dependency_overrides[get_claim_service] = lambda: claims

    def browser(name=None):
        c = TestClient(app, headers=CSRF_HEADERS)
        if name:
            assert c.post("/api/auth/register", json=ACCOUNTS[name]).status_code == 201
        return c
    return browser, report_store, claim_store


def found_report(owner):
    return owner.post("/api/reports", json=FOUND).json()["data"]["report"]["id"]


# ---------- login required ----------
@pytest.mark.parametrize("method,path,kwargs", [
    ("post", "/api/reports/1/claims", {"json": MESSAGE}), ("get", "/api/reports/1/claims", {}), ("get", "/api/claims/mine", {}),
    ("get", "/api/claims/incoming", {}), ("get", "/api/claims/1", {}), ("post", "/api/claims/1/review", {"json": {"decision": "approve"}}),
])
def test_every_claim_endpoint_needs_login(world, method, path, kwargs):
    r = getattr(world[0](), method)(path, **kwargs)
    assert r.status_code == 401 and r.json()["error"]["code"] == "not_authenticated"


# ---------- submitting ----------
def test_submit_claim(world):
    browser, report_store, _ = world
    owner, asha = browser("olivia"), browser("asha")
    rid = found_report(owner)
    r = asha.post(f"/api/reports/{rid}/claims", json=MESSAGE)
    assert r.status_code == 201
    claim = r.json()["data"]["claim"]
    assert (claim["status"], claim["role"], claim["report"]["id"]) == ("pending", "claimant", rid)
    assert report_store.rows[rid]["status"] == "claim_pending"


def test_claimant_identity_comes_from_the_session_only(world):
    browser, _, claim_store = world
    owner, asha = browser("olivia"), browser("asha")
    rid = found_report(owner)
    assert asha.post(f"/api/reports/{rid}/claims", json={**MESSAGE, "claimant_id": 1}).status_code == 422
    assert asha.post(f"/api/reports/{rid}/claims", json={**MESSAGE, "status": "approved"}).status_code == 422
    asha.post(f"/api/reports/{rid}/claims", json=MESSAGE)
    assert [c["claimant_id"] for c in claim_store.claims.values()] == [2]   # Asha is user 2


@pytest.mark.parametrize("body", [{}, {"message": ""}, {"message": "short"}, {"message": "x" * 501}, {"message": "Phone 9876543210 call"}])
def test_invalid_claim_bodies(world, body):
    browser, _, _ = world
    rid = found_report(browser("olivia"))
    r = browser("asha").post(f"/api/reports/{rid}/claims", json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize("bad_id", ["abc", "0", "-1"])
def test_invalid_report_ids(world, bad_id):
    assert world[0]("asha").post(f"/api/reports/{bad_id}/claims", json=MESSAGE).status_code == 422


def test_missing_report_is_404(world):
    r = world[0]("asha").post("/api/reports/9999/claims", json=MESSAGE)
    assert r.status_code == 404 and r.json()["error"]["code"] == "report_not_found"


def test_cannot_claim_own_report(world):
    owner = world[0]("olivia")
    r = owner.post(f"/api/reports/{found_report(owner)}/claims", json=MESSAGE)
    assert r.status_code == 403 and r.json()["error"]["code"] == "cannot_claim_own_report"


def test_cannot_claim_lost_closed_or_resolved_reports(world):
    browser, _, _ = world
    owner, asha = browser("olivia"), browser("asha")
    lost = owner.post("/api/reports", json=LOST).json()["data"]["report"]["id"]
    closed, resolved = found_report(owner), found_report(owner)
    owner.post(f"/api/reports/{closed}/status", json={"status": "closed"})
    owner.post(f"/api/reports/{resolved}/status", json={"status": "resolved"})
    r = asha.post(f"/api/reports/{lost}/claims", json=MESSAGE)
    assert r.status_code == 409 and r.json()["error"]["code"] == "report_not_claimable"
    assert asha.post(f"/api/reports/{closed}/claims", json=MESSAGE).status_code == 404
    r = asha.post(f"/api/reports/{resolved}/claims", json=MESSAGE)
    assert r.status_code == 409 and "no longer available" in r.json()["error"]["message"]


def test_duplicate_claim_is_409(world):
    browser, _, _ = world
    rid = found_report(browser("olivia"))
    asha = browser("asha")
    asha.post(f"/api/reports/{rid}/claims", json=MESSAGE)
    r = asha.post(f"/api/reports/{rid}/claims", json=MESSAGE)
    assert r.status_code == 409 and r.json()["error"]["code"] == "claim_already_exists"


# ---------- viewing and privacy ----------
def test_claimant_and_owner_views(world):
    browser, _, _ = world
    owner, asha, eve = browser("olivia"), browser("asha"), browser("eve")
    rid = found_report(owner)
    cid = asha.post(f"/api/reports/{rid}/claims", json=MESSAGE).json()["data"]["claim"]["id"]
    mine = asha.get("/api/claims/mine").json()["data"]
    assert mine["total"] == 1 and mine["items"][0]["claimant"] is None
    assert asha.get("/api/claims/mine", params={"report_id": rid}).json()["data"]["total"] == 1
    incoming = owner.get("/api/claims/incoming").json()["data"]
    assert incoming["total"] == 1 and incoming["items"][0]["claimant"] == {"display_name": "Asha"}
    assert owner.get(f"/api/reports/{rid}/claims").json()["data"]["items"][0]["message"] == MESSAGE["message"]
    assert owner.get("/api/claims/mine").json()["data"]["total"] == 0 and eve.get("/api/claims/incoming").json()["data"]["total"] == 0
    assert asha.get(f"/api/claims/{cid}").status_code == 200 and owner.get(f"/api/claims/{cid}").status_code == 200


def test_strangers_cannot_see_or_probe_claims(world):
    browser, _, _ = world
    owner, asha, eve = browser("olivia"), browser("asha"), browser("eve")
    rid = found_report(owner)
    cid = asha.post(f"/api/reports/{rid}/claims", json=MESSAGE).json()["data"]["claim"]["id"]
    seen = eve.get(f"/api/claims/{cid}")
    missing = eve.get("/api/claims/9999")
    assert seen.status_code == missing.status_code == 404 and seen.json() == missing.json()   # no hint that it exists
    r = eve.get(f"/api/reports/{rid}/claims")
    assert r.status_code == 403 and "red sticker" not in r.text
    assert asha.get(f"/api/reports/{rid}/claims").status_code == 403    # a claimant cannot list a report's claims either
    assert eve.get("/api/claims/mine").json()["data"]["items"] == []


def test_private_detail_stays_private_and_claims_expose_no_contact_data(world):
    browser, _, _ = world
    owner, asha = browser("olivia"), browser("asha")
    rid = found_report(owner)
    asha.post(f"/api/reports/{rid}/claims", json=MESSAGE)
    everything = asha.get(f"/api/reports/{rid}").text + asha.get("/api/claims/mine").text + asha.get("/api/reports").text
    assert "Sticker colour is red" not in everything
    owner_view = owner.get("/api/claims/incoming").text
    for leak in ("asha@example.test", "claimant_id", "owner_id", "password", "contact"):
        assert leak not in owner_view


# ---------- reviewing ----------
def test_approve_resolves_the_report_and_rejects_the_rest(world):
    browser, report_store, _ = world
    owner, asha, ben = browser("olivia"), browser("asha"), browser("ben")
    rid = found_report(owner)
    a = asha.post(f"/api/reports/{rid}/claims", json=MESSAGE).json()["data"]["claim"]["id"]
    b = ben.post(f"/api/reports/{rid}/claims", json=MESSAGE).json()["data"]["claim"]["id"]
    r = owner.post(f"/api/claims/{a}/review", json={"decision": "approve", "note": "Sticker matches."})
    assert r.status_code == 200 and r.json()["data"]["claim"]["status"] == "approved"
    assert report_store.rows[rid]["status"] == "resolved"
    assert owner.get(f"/api/reports/{rid}").json()["data"]["report"]["status"] == "resolved"
    assert ben.get(f"/api/claims/{b}").json()["data"]["claim"]["status"] == "rejected"
    assert asha.get(f"/api/claims/{a}").json()["data"]["claim"]["review_note"] == "Sticker matches."


def test_reject_and_report_reopens(world):
    browser, report_store, _ = world
    owner, asha = browser("olivia"), browser("asha")
    rid = found_report(owner)
    cid = asha.post(f"/api/reports/{rid}/claims", json=MESSAGE).json()["data"]["claim"]["id"]
    assert owner.post(f"/api/claims/{cid}/review", json={"decision": "reject"}).json()["data"]["claim"]["status"] == "rejected"
    assert report_store.rows[rid]["status"] == "open"


def test_only_the_owner_can_review(world):
    browser, report_store, claim_store = world
    owner, asha, eve = browser("olivia"), browser("asha"), browser("eve")
    rid = found_report(owner)
    cid = asha.post(f"/api/reports/{rid}/claims", json=MESSAGE).json()["data"]["claim"]["id"]
    r = asha.post(f"/api/claims/{cid}/review", json={"decision": "approve"})       # self-approval attempt
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    assert eve.post(f"/api/claims/{cid}/review", json={"decision": "approve"}).status_code == 404
    assert claim_store.claims[cid]["status"] == "pending" and report_store.rows[rid]["status"] == "claim_pending"


def test_repeated_and_conflicting_reviews_are_409(world):
    browser, _, _ = world
    owner, asha = browser("olivia"), browser("asha")
    rid = found_report(owner)
    cid = asha.post(f"/api/reports/{rid}/claims", json=MESSAGE).json()["data"]["claim"]["id"]
    owner.post(f"/api/claims/{cid}/review", json={"decision": "approve"})
    for decision in ("approve", "reject"):
        r = owner.post(f"/api/claims/{cid}/review", json={"decision": decision})
        assert r.status_code == 409 and r.json()["error"]["code"] == "claim_already_reviewed"


@pytest.mark.parametrize("body", [{}, {"decision": "maybe"}, {"decision": "approve", "reviewed_by": 9}, {"decision": "approve", "status": "approved"}])
def test_invalid_review_bodies(world, body):
    browser, _, _ = world
    owner, asha = browser("olivia"), browser("asha")
    cid = asha.post(f"/api/reports/{found_report(owner)}/claims", json=MESSAGE).json()["data"]["claim"]["id"]
    assert owner.post(f"/api/claims/{cid}/review", json=body).status_code == 422


def test_invalid_query_parameters(world):
    c = world[0]("asha")
    for params in ({"page": 0}, {"status": "deleted"}, {"report_id": 0}, {"page_size": 99}, {"x": 1}):
        assert c.get("/api/claims/mine", params=params).status_code == 422


# ---------- database problems and regression ----------
def test_database_failure_is_a_safe_503_and_changes_nothing(world):
    browser, report_store, claim_store = world
    owner, asha = browser("olivia"), browser("asha")
    rid = found_report(owner)
    claim_store.fail = DatabaseUnavailable()
    r = asha.post(f"/api/reports/{rid}/claims", json=MESSAGE)
    assert r.status_code == 503 and r.json()["error"]["code"] == "database_unavailable"
    assert asha.get("/api/claims/mine").status_code == 503
    claim_store.fail = None
    assert claim_store.claims == {} and report_store.rows[rid]["status"] == "open"


def test_with_no_database_the_real_wiring_never_pretends(client):
    assert client.post("/api/reports/1/claims", json=MESSAGE).status_code == 401   # login is checked first


def test_csrf_protection_covers_claim_routes(world):
    asha = world[0]("asha")
    asha.headers.pop("X-Requested-With")
    assert asha.post("/api/reports/1/claims", json=MESSAGE).status_code == 403


def test_report_status_model_still_blocks_owner_closing_during_claims(world):
    browser, _, _ = world
    owner, asha = browser("olivia"), browser("asha")
    rid = found_report(owner)
    asha.post(f"/api/reports/{rid}/claims", json=MESSAGE)
    r = owner.post(f"/api/reports/{rid}/status", json={"status": "closed"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_status_change"
