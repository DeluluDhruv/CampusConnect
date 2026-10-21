"""The claims workflow with in-memory test doubles (fakes.py): no MySQL, no HTTP."""
from datetime import date

import pytest

from fakes import FakeClaimStore, FakeReportStore
from schemas.claims import ClaimCreate, ClaimQuery, ClaimReview
from schemas.reports import ReportCreate
from services.claim_rules import (
    AUTO_REJECT_NOTE, CannotClaimOwnReport, ClaimAlreadyExists, ClaimAlreadyReviewed, ClaimNotFound, NotReportOwner, ReportNotClaimable,
)
from services.claim_service import ClaimService
from services.photo_service import PhotoStorage
from services.report_service import NotYourReport, ReportNotFound, ReportService

OWNER = {"id": 1, "email": "owner@example.test", "display_name": "Olivia", "role": "student"}
ASHA = {"id": 2, "email": "asha@example.test", "display_name": "Asha", "role": "student"}
BEN = {"id": 3, "email": "ben@example.test", "display_name": "Ben", "role": "student"}
EVE = {"id": 4, "email": "eve@example.test", "display_name": "Eve", "role": "student"}
NAMES = {u["id"]: u["display_name"] for u in (OWNER, ASHA, BEN, EVE)}
CLAIM = ClaimCreate(message="It has a red sticker on the back.")


@pytest.fixture
def world(tmp_path):
    store = FakeReportStore()
    reports = ReportService(store, PhotoStorage(tmp_path))
    claims = ClaimService(FakeClaimStore(store, NAMES), store)

    def make(report_type="found", user=OWNER):
        data = {"report_type": report_type, "title": "Calculator", "category": "Electronics", "description": "Blue scientific calculator.",
                "location": "Library", "event_date": date.today()}
        if report_type == "found":
            data["private_verification_detail"] = "Sticker colour"
        return reports.create(user, ReportCreate(**data))["id"]
    return claims, reports, store, make


def test_claim_is_submitted_for_the_logged_in_user_and_marks_the_report_pending(world):
    claims, _, store, make = world
    rid = make()
    c = claims.submit(ASHA, rid, CLAIM)
    assert (c["status"], c["role"], c["claimant"]) == ("pending", "claimant", None)
    assert store.rows[rid]["status"] == "claim_pending" and claims.store.claims[c["id"]]["claimant_id"] == ASHA["id"]


def test_missing_report(world):
    claims, *_ = world
    with pytest.raises(ReportNotFound):
        claims.submit(ASHA, 999, CLAIM)


def test_own_report_cannot_be_claimed(world):
    claims, _, _, make = world
    with pytest.raises(CannotClaimOwnReport):
        claims.submit(OWNER, make(), CLAIM)


def test_lost_reports_cannot_be_claimed(world):
    claims, _, _, make = world
    with pytest.raises(ReportNotClaimable):
        claims.submit(ASHA, make("lost"), CLAIM)


def test_closed_and_resolved_reports_are_not_claimable(world):
    claims, reports, _, make = world
    closed, resolved = make(), make()
    reports.change_status(OWNER, closed, "closed")
    reports.change_status(OWNER, resolved, "resolved")
    with pytest.raises(ReportNotFound):
        claims.submit(ASHA, closed, CLAIM)
    with pytest.raises(ReportNotClaimable, match="no longer available"):
        claims.submit(ASHA, resolved, CLAIM)


def test_duplicate_claims_are_refused_but_other_people_can_still_claim(world):
    claims, _, _, make = world
    rid = make()
    claims.submit(ASHA, rid, CLAIM)
    with pytest.raises(ClaimAlreadyExists):
        claims.submit(ASHA, rid, ClaimCreate(message="Trying again with other words."))
    assert claims.submit(BEN, rid, CLAIM)["status"] == "pending"


def test_claimant_sees_only_their_own_claims(world):
    claims, _, _, make = world
    r1, r2 = make(), make()
    claims.submit(ASHA, r1, CLAIM)
    claims.submit(BEN, r1, CLAIM)
    claims.submit(ASHA, r2, CLAIM)
    mine = claims.list_mine(ASHA, ClaimQuery())
    assert mine["total"] == 2 and {i["report"]["id"] for i in mine["items"]} == {r1, r2}
    assert claims.list_mine(EVE, ClaimQuery())["total"] == 0
    assert claims.list_mine(ASHA, ClaimQuery(report_id=r2))["total"] == 1


def test_owner_sees_incoming_claims_with_the_claimant_name_only(world):
    claims, _, _, make = world
    rid = make()
    claims.submit(ASHA, rid, CLAIM)
    incoming = claims.list_incoming(OWNER, ClaimQuery())
    item = incoming["items"][0]
    assert incoming["total"] == 1 and item["role"] == "owner" and item["claimant"] == {"display_name": "Asha"}
    assert "asha@example.test" not in str(incoming)
    assert claims.list_incoming(ASHA, ClaimQuery())["total"] == 0   # a claimant has no incoming claims on others' reports


def test_claims_on_a_report_are_visible_only_to_its_owner(world):
    claims, _, _, make = world
    rid = make()
    claims.submit(ASHA, rid, CLAIM)
    assert claims.list_for_report(OWNER, rid, ClaimQuery())["total"] == 1
    with pytest.raises(NotYourReport):
        claims.list_for_report(ASHA, rid, ClaimQuery())
    with pytest.raises(ReportNotFound):
        claims.list_for_report(OWNER, 999, ClaimQuery())


def test_only_the_two_parties_can_open_a_claim(world):
    claims, _, _, make = world
    c = claims.submit(ASHA, make(), CLAIM)
    assert claims.get(ASHA, c["id"])["role"] == "claimant" and claims.get(OWNER, c["id"])["role"] == "owner"
    with pytest.raises(ClaimNotFound):
        claims.get(EVE, c["id"])          # a stranger cannot even tell the claim exists
    with pytest.raises(ClaimNotFound):
        claims.get(ASHA, 999)


def test_approval_resolves_the_report_and_rejects_other_pending_claims(world):
    claims, _, store, make = world
    rid = make()
    a, b = claims.submit(ASHA, rid, CLAIM), claims.submit(BEN, rid, CLAIM)
    done = claims.review(OWNER, a["id"], ClaimReview(decision="approve", note="Matches the sticker."))
    assert done["status"] == "approved" and done["review_note"] == "Matches the sticker." and done["reviewed_at"]
    assert store.rows[rid]["status"] == "resolved" and store.rows[rid]["resolved_at"] is not None
    other = claims.get(BEN, b["id"])
    assert other["status"] == "rejected" and other["review_note"] == AUTO_REJECT_NOTE   # kept, not deleted
    assert len(claims.store.claims) == 2


def test_after_approval_nobody_can_claim_or_approve_again(world):
    claims, reports, _, make = world
    rid = make()
    a = claims.submit(ASHA, rid, CLAIM)
    claims.review(OWNER, a["id"], ClaimReview(decision="approve"))
    with pytest.raises(ReportNotClaimable):
        claims.submit(EVE, rid, CLAIM)
    with pytest.raises(ClaimAlreadyReviewed):
        claims.review(OWNER, a["id"], ClaimReview(decision="approve"))
    with pytest.raises(ClaimAlreadyReviewed):
        claims.review(OWNER, a["id"], ClaimReview(decision="reject"))     # conflicting decision on a reviewed claim


def test_rejecting_the_last_pending_claim_reopens_the_report(world):
    claims, _, store, make = world
    rid = make()
    a, b = claims.submit(ASHA, rid, CLAIM), claims.submit(BEN, rid, CLAIM)
    claims.review(OWNER, a["id"], ClaimReview(decision="reject"))
    assert store.rows[rid]["status"] == "claim_pending"                    # Ben is still waiting
    claims.review(OWNER, b["id"], ClaimReview(decision="reject", note="Details do not match."))
    assert store.rows[rid]["status"] == "open"
    assert claims.submit(EVE, rid, CLAIM)["status"] == "pending"            # open again for new claimants


def test_a_rejected_claimant_cannot_claim_again(world):
    claims, _, _, make = world
    rid = make()
    c = claims.submit(ASHA, rid, CLAIM)
    claims.review(OWNER, c["id"], ClaimReview(decision="reject"))
    with pytest.raises(ClaimAlreadyExists):
        claims.submit(ASHA, rid, CLAIM)


def test_only_the_report_owner_can_review(world):
    claims, _, store, make = world
    rid = make()
    c = claims.submit(ASHA, rid, CLAIM)
    with pytest.raises(NotReportOwner):                                   # the claimant approving their own claim
        claims.review(ASHA, c["id"], ClaimReview(decision="approve"))
    with pytest.raises(ClaimNotFound):                                    # a stranger
        claims.review(EVE, c["id"], ClaimReview(decision="approve"))
    assert store.rows[rid]["status"] == "claim_pending" and claims.store.claims[c["id"]]["status"] == "pending"


def test_review_of_a_missing_claim(world):
    claims, *_ = world
    with pytest.raises(ClaimNotFound):
        claims.review(OWNER, 999, ClaimReview(decision="approve"))


def test_a_report_with_pending_claims_cannot_be_closed_by_the_owner(world):
    claims, reports, _, make = world
    rid = make()
    claims.submit(ASHA, rid, CLAIM)
    with pytest.raises(Exception, match="cannot be changed"):
        reports.change_status(OWNER, rid, "closed")


def test_database_errors_do_not_pretend_to_succeed(world):
    claims, _, store, make = world
    rid = make()
    claims.store.fail = RuntimeError("db down")
    with pytest.raises(RuntimeError):
        claims.submit(ASHA, rid, CLAIM)
    claims.store.fail = None
    assert claims.store.claims == {} and store.rows[rid]["status"] == "open"
