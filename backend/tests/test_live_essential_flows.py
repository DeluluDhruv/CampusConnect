"""Essential website flows against a REAL MySQL (no test doubles). Each test creates its own throw-away accounts and reports
and removes them afterwards; nothing else in the database is read for assertions or touched."""
import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient

from core.errors import AppError
from db.connection import Database
from live_helpers import PASSWORD, make_live_fixture

pytestmark = pytest.mark.live_db
live = make_live_fixture()
TODAY = date.today().isoformat()


def lost(**kw):
    return {"report_type": "lost", "title": "Live calculator", "category": "Electronics", "description": "Blue scientific calculator with a scratch.",
            "location": "Library", "event_date": TODAY, **kw}


def found(**kw):
    return {"report_type": "found", "title": "Live found calculator", "category": "Electronics", "description": "Blue scientific calculator, scratched.",
            "location": "Library", "event_date": TODAY, "private_verification_detail": "red sticker inside the lid",
            "verification_question": "What is stuck inside the lid?", **kw}


def rid_of(resp):
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]["report"]["id"]


# 1. register / login / reload / logout / expiry -----------------------------------------------------------------
def test_register_reload_logout_and_login_again(live):
    a = live.user("Asha")
    me = a.get("/api/auth/me")                                         # "reload while authenticated": the cookie alone identifies the user
    assert me.status_code == 200 and me.json()["data"]["user"]["display_name"] == "Asha"
    assert "password" not in me.text and "hash" not in me.text.lower()
    assert a.post("/api/auth/logout").status_code == 200
    assert a.get("/api/auth/me").status_code == 401                    # logged out for real
    again, r = live.login(a.email)
    assert r.status_code == 200 and again.get("/api/auth/me").status_code == 200


def test_duplicate_registration_wrong_password_and_invalid_input(live):
    a = live.user()
    dup = live.anon().post("/api/auth/register", json={"display_name": "X", "email": a.email.upper(), "password": PASSWORD})
    assert dup.status_code == 409                                      # e-mail is unique regardless of case
    c = live.anon()
    assert c.post("/api/auth/login", json={"email": a.email, "password": "wrong-password-1"}).status_code == 401
    assert c.post("/api/auth/register", json={"display_name": "X", "email": "not-an-email", "password": PASSWORD}).status_code == 422
    assert c.post("/api/auth/register", json={"display_name": "X", "email": "x@example.test", "password": "short"}).status_code == 422


def test_two_sessions_for_two_people_are_independent_and_expiry_logs_out(live):
    a, b = live.user("Asha"), live.user("Ben")
    assert a.get("/api/auth/me").json()["data"]["user"]["display_name"] == "Asha"
    assert b.get("/api/auth/me").json()["data"]["user"]["display_name"] == "Ben"
    live.expire_sessions(a.email)
    assert a.get("/api/auth/me").status_code == 401                    # expired in the database: no longer valid
    assert a.post("/api/reports", json=lost()).status_code == 401
    assert b.get("/api/auth/me").status_code == 200                    # Ben is unaffected
    fresh, r = live.login(a.email)
    assert r.status_code == 200 and fresh.get("/api/auth/me").status_code == 200


def test_requests_without_the_csrf_header_are_refused(live):
    a = live.user()
    bare = TestClient(live.app())
    bare.cookies.update(a.cookies)
    assert bare.post("/api/reports", json=lost()).status_code == 403


# 2-3. create, browse, search, filter, paginate, detail ---------------------------------------------------------
def test_create_browse_search_filter_paginate_and_detail(live):
    a, b = live.user("Asha"), live.user("Ben")
    tag = uuid.uuid4().hex[:8]
    ids = [rid_of(a.post("/api/reports", json=lost(title=f"Zorp{tag} item {i}", location="Library" if i % 2 else "Canteen"))) for i in range(5)]
    fid = rid_of(b.post("/api/reports", json=found(title=f"Zorp{tag} found thing", category="Keys")))
    anon = live.anon()
    allq = anon.get("/api/reports", params={"q": f"Zorp{tag}"}).json()["data"]
    assert allq["total"] == 6
    assert anon.get("/api/reports", params={"q": f"Zorp{tag}", "type": "found"}).json()["data"]["total"] == 1
    assert anon.get("/api/reports", params={"q": f"Zorp{tag}", "category": "Keys"}).json()["data"]["total"] == 1
    assert anon.get("/api/reports", params={"q": f"Zorp{tag}", "location": "Canteen"}).json()["data"]["total"] == 3
    assert anon.get("/api/reports", params={"q": f"Zorp{tag}", "status": "open"}).json()["data"]["total"] == 6
    assert anon.get("/api/reports", params={"q": f"Zorp{tag}", "since": 7}).json()["data"]["total"] == 6
    p1 = anon.get("/api/reports", params={"q": f"Zorp{tag}", "page_size": 4, "page": 1}).json()["data"]
    p2 = anon.get("/api/reports", params={"q": f"Zorp{tag}", "page_size": 4, "page": 2}).json()["data"]
    assert (p1["total_pages"], len(p1["items"]), len(p2["items"])) == (2, 4, 2)
    assert not {r["id"] for r in p1["items"]} & {r["id"] for r in p2["items"]}
    assert anon.get("/api/reports", params={"page_size": 1000}).status_code == 422
    assert anon.get("/api/reports", params={"type": "banana"}).status_code == 422
    assert anon.get("/api/reports", params={"q": "%" + tag}).json()["data"]["total"] == 0        # wildcards are literal
    detail = anon.get(f"/api/reports/{fid}").json()["data"]["report"]
    assert detail["title"].startswith("Zorp") and detail["is_owner"] is False and detail.get("private_verification_detail") is None
    assert "red sticker" not in anon.get("/api/reports", params={"q": f"Zorp{tag}"}).text
    assert anon.get(f"/api/reports/{ids[0]}").status_code == 200 and anon.get("/api/reports/999999999").status_code == 404
    assert anon.get("/api/reports/0").status_code == 422


def test_report_validation_rejects_bad_input(live):
    a = live.user()
    for bad in ({"title": ""}, {"category": "Nonsense"}, {"event_date": "2999-01-01"}, {"description": "short"}, {"user_id": 1}, {"title": "call 0123456789012"}):
        assert a.post("/api/reports", json=lost(**bad)).status_code == 422, bad
    assert a.post("/api/reports", json=lost(private_verification_detail="x secret")).status_code == 422   # lost reports have none
    assert live.anon().post("/api/reports", json=lost()).status_code == 401


# 4-5. edit, ownership, status rules -------------------------------------------------------------------------
def test_edit_ownership_and_status_rules(live):
    a, b = live.user("Asha"), live.user("Ben")
    rid = rid_of(a.post("/api/reports", json=lost()))
    assert b.patch(f"/api/reports/{rid}", json={"title": "Hijack"}).status_code == 403
    assert b.post(f"/api/reports/{rid}/status", json={"status": "closed"}).status_code == 403
    assert live.anon().patch(f"/api/reports/{rid}", json={"title": "Hijack"}).status_code == 401
    assert a.patch(f"/api/reports/{rid}", json={"title": "Edited title"}).json()["data"]["report"]["title"] == "Edited title"
    assert live.anon().get(f"/api/reports/{rid}").json()["data"]["report"]["title"] == "Edited title"     # persisted
    assert a.patch(f"/api/reports/{rid}", json={"report_type": "found"}).status_code == 422                # type is fixed
    closed = a.post(f"/api/reports/{rid}/status", json={"status": "closed"}).json()["data"]["report"]
    assert closed["status"] == "closed"
    assert live.anon().get(f"/api/reports/{rid}").status_code == 404                                       # hidden from others
    assert b.get(f"/api/reports/{rid}").status_code == 404
    assert a.get(f"/api/reports/{rid}").status_code == 200
    assert a.post(f"/api/reports/{rid}/status", json={"status": "open"}).json()["data"]["report"]["status"] == "open"
    assert a.post(f"/api/reports/{rid}/status", json={"status": "claim_pending"}).status_code == 422       # not a manual choice
    done = a.post(f"/api/reports/{rid}/status", json={"status": "resolved"}).json()["data"]["report"]
    assert done["status"] == "resolved" and done["resolved_at"]
    assert a.post(f"/api/reports/{rid}/status", json={"status": "open"}).status_code == 409                # resolved is final
    assert a.patch(f"/api/reports/{rid}", json={"title": "Too late"}).status_code in (403, 409)


# 6-8. claims, competing claims, contact ---------------------------------------------------------------------
def test_claim_rules_and_competing_claims_and_contact_reveal(live):
    owner, asha, ben, eve = live.user("Olivia"), live.user("Asha"), live.user("Ben"), live.user("Eve")
    owner.put("/api/account/contact", json={"contact_info": "olivia: hostel desk"})
    asha.put("/api/account/contact", json={"contact_info": "asha: WhatsApp group"})
    fid = rid_of(owner.post("/api/reports", json=found()))
    lid = rid_of(eve.post("/api/reports", json=lost()))
    msg = {"message": "There is a red sticker inside the lid."}
    assert live.anon().post(f"/api/reports/{fid}/claims", json=msg).status_code == 401
    assert owner.post(f"/api/reports/{fid}/claims", json=msg).status_code == 403            # own report
    assert asha.post(f"/api/reports/{lid}/claims", json=msg).status_code in (403, 409, 422)   # lost reports cannot be claimed
    assert asha.post(f"/api/reports/{fid}/claims", json={"message": "short"}).status_code == 422
    assert asha.post(f"/api/reports/{fid}/claims", json={**msg, "claimant_id": 1}).status_code == 422   # identity comes from the session
    a = asha.post(f"/api/reports/{fid}/claims", json=msg)
    assert a.status_code == 201 and a.json()["data"]["claim"]["claimant"] is None and a.json()["data"]["claim"]["role"] == "claimant"
    assert asha.post(f"/api/reports/{fid}/claims", json=msg).status_code == 409             # duplicate
    aid = a.json()["data"]["claim"]["id"]
    bid = ben.post(f"/api/reports/{fid}/claims", json=msg).json()["data"]["claim"]["id"]
    assert owner.get(f"/api/reports/{fid}").json()["data"]["report"]["status"] == "claim_pending"
    assert owner.post(f"/api/reports/{fid}/status", json={"status": "closed"}).status_code == 409   # claims must be decided first
    assert eve.get(f"/api/claims/{aid}").status_code == 404 and eve.get(f"/api/reports/{fid}/claims").status_code == 403
    assert asha.post(f"/api/claims/{aid}/review", json={"decision": "approve"}).status_code == 403   # cannot approve own claim
    assert ben.post(f"/api/claims/{aid}/review", json={"decision": "approve"}).status_code == 404   # another claimant cannot even see it
    assert owner.get("/api/claims/incoming").json()["data"]["total"] == 2
    assert asha.get("/api/claims/mine").json()["data"]["total"] == 1
    assert "hostel desk" not in asha.get(f"/api/claims/{aid}").text                          # pending: no contact
    approved = owner.post(f"/api/claims/{aid}/review", json={"decision": "approve"}).json()["data"]["claim"]
    assert approved["status"] == "approved" and approved["counterparty"]["contact_info"] == "asha: WhatsApp group"
    assert asha.get(f"/api/claims/{aid}").json()["data"]["claim"]["counterparty"]["contact_info"] == "olivia: hostel desk"
    assert owner.get(f"/api/reports/{fid}").json()["data"]["report"]["status"] == "resolved"
    b = ben.get(f"/api/claims/{bid}")
    assert b.json()["data"]["claim"]["status"] == "rejected" and "hostel desk" not in b.text and "WhatsApp" not in b.text
    assert eve.get(f"/api/claims/{aid}").status_code == 404 and "WhatsApp" not in eve.get("/api/reports").text
    assert owner.post(f"/api/claims/{aid}/review", json={"decision": "reject"}).status_code == 409   # decided already
    assert eve.post(f"/api/reports/{fid}/claims", json=msg).status_code == 409                       # resolved: not claimable


def test_rejecting_the_only_claim_reopens_the_report(live):
    owner, asha = live.user(), live.user()
    fid = rid_of(owner.post("/api/reports", json=found()))
    cid = asha.post(f"/api/reports/{fid}/claims", json={"message": "Red sticker inside the lid."}).json()["data"]["claim"]["id"]
    rej = owner.post(f"/api/claims/{cid}/review", json={"decision": "reject", "note": "Not matching"}).json()["data"]["claim"]
    assert rej["status"] == "rejected" and "hostel" not in str(rej["counterparty"])
    assert owner.get(f"/api/reports/{fid}").json()["data"]["report"]["status"] == "open"
    assert asha.post(f"/api/reports/{fid}/claims", json={"message": "Trying again, red sticker."}).status_code == 409   # one claim per person


# 9. suggestions -----------------------------------------------------------------------------------------------
def test_suggestions_are_read_only_and_owner_only(live):
    owner, finder, other = live.user(), live.user(), live.user()
    tag = uuid.uuid4().hex[:8]
    lid = rid_of(owner.post("/api/reports", json=lost(title=f"Qwerty{tag} calculator", description=f"Qwerty{tag} scientific calculator")))
    fid = rid_of(finder.post("/api/reports", json=found(title=f"Qwerty{tag} calculator found", description=f"Qwerty{tag} scientific calculator")))
    r = owner.get(f"/api/reports/{lid}/suggestions").json()["data"]
    top = r["suggestions"][0]
    assert top["id"] == fid and top["similarity"] > 0.3 and f"qwerty{tag}" in [t["term"] for t in top["shared_terms"]]
    assert "not a probability" in r["notice"]
    assert other.get(f"/api/reports/{lid}/suggestions").status_code == 403
    assert live.anon().get(f"/api/reports/{lid}/suggestions").status_code == 401
    assert finder.get(f"/api/reports/{fid}").json()["data"]["report"]["status"] == "open"
    assert owner.get("/api/claims/incoming").json()["data"]["total"] == 0 and finder.get(f"/api/reports/{fid}/claims").json()["data"]["total"] == 0


# 10. dashboard data is real -------------------------------------------------------------------------------------
def test_dashboard_endpoints_return_only_my_real_data(live):
    a, b = live.user("Asha"), live.user("Ben")
    assert a.get("/api/reports/mine").json()["data"]["total"] == 0 and a.get("/api/claims/mine").json()["data"]["total"] == 0
    rid = rid_of(a.post("/api/reports", json=lost(title="My real report")))
    mine = a.get("/api/reports/mine").json()["data"]
    assert mine["total"] == 1 and mine["items"][0]["id"] == rid and b.get("/api/reports/mine").json()["data"]["total"] == 0


# errors ---------------------------------------------------------------------------------------------------------
def test_database_unavailable_gives_503_not_success(live):
    from dataclasses import replace
    from core.config import load_settings
    s = load_settings()
    dead = Database(replace(s.db, port=1, connect_timeout=1))          # nothing listens on port 1
    c = live.anon(live.app(dead))
    for r in (c.get("/api/reports"), c.post("/api/auth/login", json={"email": "x@example.test", "password": PASSWORD}),
              c.post("/api/auth/register", json={"display_name": "X", "email": "x@example.test", "password": PASSWORD})):
        assert r.status_code == 503 and r.json()["ok"] is False and r.json()["error"]["code"] == "database_unavailable"
    assert "traceback" not in r.text.lower() and "mysql" not in r.text.lower()


def test_malformed_requests_fail_cleanly(live):
    a = live.user()
    assert a.post("/api/reports", content=b"{not json", headers={"Content-Type": "application/json"}).status_code == 422
    assert a.get("/api/reports/abc").status_code == 422
    assert a.post("/api/claims/999999999/review", json={"decision": "approve"}).status_code == 404
    assert a.post("/api/claims/1/review", json={"decision": "maybe"}).status_code == 422
