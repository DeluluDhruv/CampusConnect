import pytest
from pydantic import ValidationError

from schemas.claims import ClaimCreate, ClaimQuery, ClaimReview
from services.claim_rules import (
    CannotClaimOwnReport, ClaimAlreadyReviewed, ClaimNotFound, NotReportOwner, ReportNotClaimable, check_claimable, check_reviewable,
)
from services.report_service import ReportNotFound

FOUND_OPEN = {"id": 1, "user_id": 10, "report_type": "found", "status": "open"}


# ---------- schemas ----------
def test_valid_claim_message_is_trimmed():
    assert ClaimCreate(message="  It has a red sticker on the back.  ").message == "It has a red sticker on the back."


@pytest.mark.parametrize("message", ["", "   ", "too short", "x" * 501, "Call 9876543210 now ok", "mail me a@b.com please", "bad\x00chars here ok"])
def test_invalid_claim_messages(message):
    with pytest.raises(ValidationError):
        ClaimCreate(message=message)


@pytest.mark.parametrize("extra", [{"claimant_id": 5}, {"status": "approved"}, {"report_id": 2}, {"user_id": 1}])
def test_claimant_identity_and_status_cannot_be_sent(extra):
    with pytest.raises(ValidationError, match="Extra inputs"):
        ClaimCreate(message="It has a red sticker on the back.", **extra)


def test_missing_message():
    with pytest.raises(ValidationError):
        ClaimCreate()


def test_review_decisions_and_notes():
    assert ClaimReview(decision="approve").note is None
    assert ClaimReview(decision="reject", note="  Not matching  ").note == "Not matching"
    assert ClaimReview(decision="reject", note="   ").note is None
    for bad in ({"decision": "maybe"}, {"decision": "approved"}, {}, {"decision": "approve", "note": "x" * 501},
                {"decision": "approve", "reviewed_by": 3}, {"decision": "approve", "status": "approved"}):
        with pytest.raises(ValidationError):
            ClaimReview(**bad)


@pytest.mark.parametrize("bad", [{"page": 0}, {"page_size": 51}, {"status": "deleted"}, {"report_id": 0}, {"report_id": "x"}, {"other": 1}])
def test_invalid_claim_queries(bad):
    with pytest.raises(ValidationError):
        ClaimQuery(**bad)


# ---------- eligibility rules ----------
def test_eligible_reports_pass():
    check_claimable(FOUND_OPEN, claimant_id=2)
    check_claimable({**FOUND_OPEN, "status": "claim_pending"}, claimant_id=2)  # several people may claim at once


def test_missing_report():
    with pytest.raises(ReportNotFound):
        check_claimable(None, 2)


def test_own_report_cannot_be_claimed():
    with pytest.raises(CannotClaimOwnReport) as err:
        check_claimable(FOUND_OPEN, claimant_id=10)
    assert err.value.status_code == 403


def test_lost_reports_cannot_be_claimed():
    with pytest.raises(ReportNotClaimable, match="Only found"):
        check_claimable({**FOUND_OPEN, "report_type": "lost"}, 2)


@pytest.mark.parametrize("status", ["resolved"])
def test_finished_reports_are_not_available(status):
    with pytest.raises(ReportNotClaimable, match="no longer available"):
        check_claimable({**FOUND_OPEN, "status": status}, 2)


def test_closed_reports_look_missing_to_others_but_not_to_the_owner():
    closed = {**FOUND_OPEN, "status": "closed"}
    with pytest.raises(ReportNotFound):
        check_claimable(closed, 2)
    with pytest.raises(CannotClaimOwnReport):
        check_claimable(closed, 10)


# ---------- reviewability ----------
def test_review_rules():
    claim, report = {"status": "pending"}, {"user_id": 10}
    check_reviewable(claim, report, 10)
    with pytest.raises(ClaimNotFound):
        check_reviewable(None, report, 10)
    with pytest.raises(NotReportOwner):
        check_reviewable(claim, report, 99)
    with pytest.raises(ClaimAlreadyReviewed, match="already approved"):
        check_reviewable({"status": "approved"}, report, 10)
