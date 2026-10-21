"""The finder's public verification question (Phase 10). Uses in-memory TEST DOUBLES (fakes.py), not MySQL.

The question is public and is shown to people who claim the item. The ANSWER stays private, so the question may never give it away.
"""
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api.deps import get_auth_service, get_report_service
from conftest import CSRF_HEADERS, make_settings
from fakes import FakeReportStore, make_service
from main import create_app
from schemas.reports import ReportCreate, ReportUpdate
from services.photo_service import PhotoStorage
from services.report_service import ReportService

TODAY = date.today().isoformat()
FOUND = {"report_type": "found", "title": "Blue calculator", "category": "Electronics", "description": "Blue scientific calculator.",
         "location": "Library", "event_date": TODAY, "private_verification_detail": "Red sticker on the back"}
LOST = {k: v for k, v in FOUND.items() if k != "private_verification_detail"} | {"report_type": "lost"}
QUESTION = "What is stuck on the back of it?"
ACCOUNTS = {n: {"display_name": n.title(), "email": f"{n}@example.test", "password": "a-good-password"} for n in ("olivia", "asha")}


# ---------------- schema rules ----------------
def test_a_found_report_may_have_a_question_but_does_not_need_one():
    assert ReportCreate(**{**FOUND, "verification_question": QUESTION}).verification_question == QUESTION
    assert ReportCreate(**FOUND).verification_question is None                          # optional: existing flows keep working
    assert ReportCreate(**{**FOUND, "verification_question": "   "}).verification_question is None


def test_a_lost_report_cannot_have_a_question():
    with pytest.raises(ValidationError, match="only for found"):
        ReportCreate(**{**LOST, "verification_question": QUESTION})


@pytest.mark.parametrize("question", ["why?", "x" * 201, "Call 9876543210 to answer", "mail a@b.com for the answer", "bad\x00char question"])
def test_invalid_questions_are_refused(question):
    with pytest.raises(ValidationError):
        ReportCreate(**{**FOUND, "verification_question": question})


@pytest.mark.parametrize("question", ["Is it a red sticker on the back?", "Tell me about the RED  STICKER on the back please", "red sticker on the back"])
def test_the_question_must_not_give_the_private_answer_away(question):
    with pytest.raises(ValidationError, match="must not contain the private answer"):
        ReportCreate(**{**FOUND, "verification_question": question})


def test_update_accepts_a_question_and_rejects_unknown_fields():
    assert ReportUpdate(verification_question=QUESTION).verification_question == QUESTION
    with pytest.raises(ValidationError):
        ReportUpdate(verification_question=QUESTION, claimant_question="x")


# ---------------- through the service and the API ----------------
@pytest.fixture
def world(tmp_path):
    auth, _, _ = make_service()
    store = FakeReportStore()
    reports = ReportService(store, PhotoStorage(tmp_path))
    app = create_app(make_settings())
    app.dependency_overrides[get_auth_service] = lambda: auth
    app.dependency_overrides[get_report_service] = lambda: reports

    def browser(name=None):
        c = TestClient(app, headers=CSRF_HEADERS)
        if name:
            assert c.post("/api/auth/register", json=ACCOUNTS[name]).status_code == 201
        return c
    return browser, store


def test_the_question_is_public_but_the_answer_is_not(world):
    browser, _ = world
    owner, anon = browser("olivia"), browser()
    rid = owner.post("/api/reports", json={**FOUND, "verification_question": QUESTION}).json()["data"]["report"]["id"]
    public = anon.get(f"/api/reports/{rid}").json()["data"]["report"]
    assert public["verification_question"] == QUESTION and public["private_verification_detail"] is None
    assert "Red sticker" not in anon.get(f"/api/reports/{rid}").text + anon.get("/api/reports").text
    assert owner.get(f"/api/reports/{rid}").json()["data"]["report"]["private_verification_detail"] == "Red sticker on the back"


def test_creating_with_a_question_that_leaks_the_answer_is_a_422_naming_the_field(world):
    r = world[0]("olivia").post("/api/reports", json={**FOUND, "verification_question": "Is there a red sticker on the back?"})
    assert r.status_code == 422 and "private answer" in r.text


def test_the_owner_can_add_change_and_clear_the_question(world):
    browser, store = world
    owner = browser("olivia")
    rid = owner.post("/api/reports", json=FOUND).json()["data"]["report"]["id"]
    assert owner.patch(f"/api/reports/{rid}", json={"verification_question": QUESTION}).json()["data"]["report"]["verification_question"] == QUESTION
    assert owner.patch(f"/api/reports/{rid}", json={"verification_question": ""}).json()["data"]["report"]["verification_question"] is None
    assert store.rows[rid]["verification_question"] is None


def test_an_edit_cannot_make_the_question_leak_the_existing_answer(world):
    owner = world[0]("olivia")
    rid = owner.post("/api/reports", json=FOUND).json()["data"]["report"]["id"]
    r = owner.patch(f"/api/reports/{rid}", json={"verification_question": "Is there a red sticker on the back?"})
    assert r.status_code == 422 and r.json()["error"]["fields"][0]["field"] == "verification_question"


def test_changing_the_answer_cannot_make_it_appear_in_the_existing_question(world):
    owner = world[0]("olivia")
    rid = owner.post("/api/reports", json={**FOUND, "verification_question": "Which animal is on the lid?"}).json()["data"]["report"]["id"]
    assert owner.patch(f"/api/reports/{rid}", json={"private_verification_detail": "animal is on the lid"}).status_code == 422


def test_other_users_cannot_change_the_question(world):
    browser, store = world
    owner, asha = browser("olivia"), browser("asha")
    rid = owner.post("/api/reports", json=FOUND).json()["data"]["report"]["id"]
    assert asha.patch(f"/api/reports/{rid}", json={"verification_question": QUESTION}).status_code == 403
    assert store.rows[rid]["verification_question"] is None


def test_a_lost_report_cannot_get_a_question_by_editing(world):
    owner = world[0]("olivia")
    rid = owner.post("/api/reports", json=LOST).json()["data"]["report"]["id"]
    assert owner.patch(f"/api/reports/{rid}", json={"verification_question": QUESTION}).status_code == 422
