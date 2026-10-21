"""Hand-over contact and its reveal after approval (Phase 10). Auth, reports, claims and accounts are in-memory TEST DOUBLES
(fakes.py): these check rules, routes, authorization and privacy, NOT MySQL.

Privacy rule under test: a person's contact is readable by themselves, and is shown to the OTHER party of a claim only
once that claim is APPROVED. It is never public, never shown for pending/rejected claims, and never to third parties.
"""
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api.deps import get_account_service, get_auth_service, get_claim_service, get_report_service
from conftest import CSRF_HEADERS, make_settings
from db.connection import DatabaseUnavailable
from fakes import ContactsView, FakeAccountStore, FakeClaimStore, FakeReportStore, make_service
from main import create_app
from schemas.account import ContactUpdate
from services.account_service import AccountService
from services.claim_service import ClaimService
from services.photo_service import PhotoStorage
from services.report_service import ReportService

TODAY = date.today().isoformat()
FOUND = {"report_type": "found", "title": "Blue calculator", "category": "Electronics", "description": "Blue scientific calculator.",
         "location": "Library", "event_date": TODAY, "private_verification_detail": "Red sticker on the back"}
MESSAGE = {"message": "It has a red sticker on the back."}
OWNER_CONTACT, ASHA_CONTACT, BEN_CONTACT = "WhatsApp: owner at the library desk", "asha on the hostel notice board", "ben via class WhatsApp group"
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
    account_store = FakeAccountStore(auth_store.users)
    claim_store = FakeClaimStore(report_store, Names(auth_store.users), ContactsView(auth_store.users))
    app = create_app(make_settings())
    app.dependency_overrides[get_auth_service] = lambda: auth
    app.dependency_overrides[get_report_service] = lambda: ReportService(report_store, PhotoStorage(tmp_path))
    app.dependency_overrides[get_claim_service] = lambda: ClaimService(claim_store, report_store)
    app.dependency_overrides[get_account_service] = lambda: AccountService(account_store)

    def browser(name=None):
        c = TestClient(app, headers=CSRF_HEADERS)
        if name:
            assert c.post("/api/auth/register", json=ACCOUNTS[name]).status_code == 201
        return c
    return browser, account_store, auth_store


def put_contact(client, value):
    return client.put("/api/account/contact", json={"contact_info": value})


def claim_setup(browser, *, owner_contact=OWNER_CONTACT, claimants=(("asha", ASHA_CONTACT),)):
    owner = browser("olivia")
    if owner_contact:
        put_contact(owner, owner_contact)
    rid = owner.post("/api/reports", json=FOUND).json()["data"]["report"]["id"]
    out = {}
    for name, contact in claimants:
        c = browser(name)
        if contact:
            put_contact(c, contact)
        out[name] = (c, c.post(f"/api/reports/{rid}/claims", json=MESSAGE).json()["data"]["claim"]["id"])
    return owner, rid, out


# ---------------- the account contact itself ----------------
def test_contact_needs_login(world):
    anon = world[0]()
    assert anon.get("/api/account/contact").status_code == 401 and put_contact(anon, "x y z").status_code == 401


def test_set_read_replace_and_clear_my_contact(world):
    c = world[0]("asha")
    assert c.get("/api/account/contact").json()["data"] == {"contact_info": None}
    assert put_contact(c, "  asha   on the notice board ").json()["data"]["contact_info"] == "asha on the notice board"   # tidied
    assert c.get("/api/account/contact").json()["data"]["contact_info"] == "asha on the notice board"
    assert put_contact(c, "another way").json()["data"]["contact_info"] == "another way"
    for blank in (None, "", "   "):
        assert put_contact(c, blank).json()["data"]["contact_info"] is None


@pytest.mark.parametrize("value", ["ab", "x" * 256, "bad\x00chars here"])
def test_invalid_contact_is_refused(world, value):
    r = put_contact(world[0]("asha"), value)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


def test_unknown_fields_cannot_be_sent(world):
    c = world[0]("asha")
    assert c.put("/api/account/contact", json={"contact_info": "fine text", "user_id": 5}).status_code == 422
    assert c.put("/api/account/contact", json={"contact_info": "fine text", "role": "admin"}).status_code == 422


def test_each_person_only_sees_and_changes_their_own_contact(world):
    browser, store, _ = world
    asha, ben = browser("asha"), browser("ben")
    put_contact(asha, ASHA_CONTACT)
    assert ben.get("/api/account/contact").json()["data"]["contact_info"] is None
    put_contact(ben, BEN_CONTACT)
    assert asha.get("/api/account/contact").json()["data"]["contact_info"] == ASHA_CONTACT


def test_contact_is_never_in_auth_or_public_report_responses(world):
    browser, _, _ = world
    owner, anon = browser("olivia"), browser()
    put_contact(owner, OWNER_CONTACT)
    rid = owner.post("/api/reports", json=FOUND).json()["data"]["report"]["id"]
    everything = owner.get("/api/auth/me").text + anon.get(f"/api/reports/{rid}").text + anon.get("/api/reports").text + owner.get("/api/reports/mine").text
    assert OWNER_CONTACT not in everything and "contact_info" not in everything


def test_database_failure_gives_503_not_a_fake_success(world):
    browser, store, _ = world
    c = browser("asha")
    store.fail = DatabaseUnavailable()
    assert put_contact(c, "valid contact").status_code == 503 and c.get("/api/account/contact").status_code == 503
    store.fail = None
    assert c.get("/api/account/contact").json()["data"]["contact_info"] is None


def test_contact_schema_normalises():
    assert ContactUpdate(contact_info=" a  b  c ").contact_info == "a b c"
    assert ContactUpdate().contact_info is None
    with pytest.raises(ValidationError):
        ContactUpdate(contact_info="ab")


# ---------------- the reveal rule ----------------
def test_no_contact_is_revealed_while_a_claim_is_pending(world):
    browser, _, _ = world
    owner, rid, claims = claim_setup(browser)
    asha, cid = claims["asha"]
    incoming = owner.get("/api/claims/incoming").text + owner.get(f"/api/reports/{rid}/claims").text
    mine = asha.get("/api/claims/mine").text + asha.get(f"/api/claims/{cid}").text
    for text in (incoming, mine):
        assert ASHA_CONTACT not in text and OWNER_CONTACT not in text
    assert asha.get(f"/api/claims/{cid}").json()["data"]["claim"]["counterparty"] is None
    assert owner.get(f"/api/claims/{cid}").json()["data"]["claim"]["counterparty"] is None


def test_approval_reveals_each_persons_contact_to_the_other_party_only(world):
    browser, _, _ = world
    owner, rid, claims = claim_setup(browser)
    asha, cid = claims["asha"]
    approved = owner.post(f"/api/claims/{cid}/review", json={"decision": "approve"})
    assert approved.status_code == 200
    assert approved.json()["data"]["claim"]["counterparty"] == {"display_name": "Asha", "contact_info": ASHA_CONTACT}   # the owner sees the claimant
    seen_by_claimant = asha.get(f"/api/claims/{cid}").json()["data"]["claim"]["counterparty"]
    assert seen_by_claimant == {"display_name": "Olivia", "contact_info": OWNER_CONTACT}                               # the claimant sees the finder
    assert asha.get("/api/claims/mine").json()["data"]["items"][0]["counterparty"]["contact_info"] == OWNER_CONTACT
    assert owner.get("/api/claims/incoming").json()["data"]["items"][0]["counterparty"]["contact_info"] == ASHA_CONTACT


def test_third_parties_never_see_contacts_even_after_approval(world):
    browser, _, _ = world
    owner, rid, claims = claim_setup(browser, claimants=(("asha", ASHA_CONTACT), ("ben", BEN_CONTACT)))
    (asha, a_id), (ben, b_id) = claims["asha"], claims["ben"]
    eve = browser("eve")
    owner.post(f"/api/claims/{a_id}/review", json={"decision": "approve"})
    assert eve.get(f"/api/claims/{a_id}").status_code == 404
    assert eve.get(f"/api/reports/{rid}/claims").status_code == 403
    everything_eve_can_ask = eve.get("/api/claims/mine").text + eve.get("/api/claims/incoming").text + eve.get(f"/api/reports/{rid}").text
    assert ASHA_CONTACT not in everything_eve_can_ask and OWNER_CONTACT not in everything_eve_can_ask


def test_the_losing_claimant_gets_no_contact_when_another_claim_is_approved(world):
    browser, _, _ = world
    owner, rid, claims = claim_setup(browser, claimants=(("asha", ASHA_CONTACT), ("ben", BEN_CONTACT)))
    (asha, a_id), (ben, b_id) = claims["asha"], claims["ben"]
    owner.post(f"/api/claims/{a_id}/review", json={"decision": "approve"})
    lost = ben.get(f"/api/claims/{b_id}").json()["data"]["claim"]
    assert lost["status"] == "rejected" and lost["counterparty"] is None and OWNER_CONTACT not in ben.get("/api/claims/mine").text
    assert BEN_CONTACT not in owner.get("/api/claims/incoming").text            # the owner does not get the rejected claimant's contact either


def test_a_rejected_claim_reveals_nothing(world):
    browser, _, _ = world
    owner, rid, claims = claim_setup(browser)
    asha, cid = claims["asha"]
    owner.post(f"/api/claims/{cid}/review", json={"decision": "reject"})
    for client in (owner, asha):
        assert client.get(f"/api/claims/{cid}").json()["data"]["claim"]["counterparty"] is None


def test_a_missing_contact_is_shown_as_not_provided_not_as_an_error(world):
    browser, _, _ = world
    owner, rid, claims = claim_setup(browser, owner_contact=None, claimants=(("asha", None),))
    asha, cid = claims["asha"]
    owner.post(f"/api/claims/{cid}/review", json={"decision": "approve"})
    assert asha.get(f"/api/claims/{cid}").json()["data"]["claim"]["counterparty"] == {"display_name": "Olivia", "contact_info": None}
    assert owner.get(f"/api/claims/{cid}").json()["data"]["claim"]["counterparty"] == {"display_name": "Asha", "contact_info": None}


def test_a_contact_added_after_approval_becomes_visible_to_the_other_party(world):
    browser, _, _ = world
    owner, rid, claims = claim_setup(browser, owner_contact=None)
    asha, cid = claims["asha"]
    owner.post(f"/api/claims/{cid}/review", json={"decision": "approve"})
    assert asha.get(f"/api/claims/{cid}").json()["data"]["claim"]["counterparty"]["contact_info"] is None
    put_contact(owner, OWNER_CONTACT)
    assert asha.get(f"/api/claims/{cid}").json()["data"]["claim"]["counterparty"]["contact_info"] == OWNER_CONTACT


def test_clearing_a_contact_hides_it_again(world):
    browser, _, _ = world
    owner, rid, claims = claim_setup(browser)
    asha, cid = claims["asha"]
    owner.post(f"/api/claims/{cid}/review", json={"decision": "approve"})
    put_contact(owner, None)
    assert asha.get(f"/api/claims/{cid}").json()["data"]["claim"]["counterparty"]["contact_info"] is None


def test_claim_responses_never_include_emails_or_user_ids(world):
    browser, _, _ = world
    owner, rid, claims = claim_setup(browser)
    asha, cid = claims["asha"]
    text = owner.post(f"/api/claims/{cid}/review", json={"decision": "approve"}).text + asha.get(f"/api/claims/{cid}").text
    for leak in ("@example.test", "claimant_id", "owner_id", "password", "user_id"):
        assert leak not in text


def test_the_reveal_does_not_change_report_or_claim_rules(world):
    """Regression: approval still resolves the report and is final."""
    browser, _, _ = world
    owner, rid, claims = claim_setup(browser)
    asha, cid = claims["asha"]
    owner.post(f"/api/claims/{cid}/review", json={"decision": "approve"})
    assert owner.get(f"/api/reports/{rid}").json()["data"]["report"]["status"] == "resolved"
    assert owner.post(f"/api/claims/{cid}/review", json={"decision": "reject"}).status_code == 409
