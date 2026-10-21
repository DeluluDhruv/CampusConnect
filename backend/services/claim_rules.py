"""Claim rules and errors shared by the service and the MySQL store, with no SQL and no HTTP in here.

Decisions (also in docs/API_CLAIMS.md):
  * Only FOUND reports can be claimed, and only while their status is open or claim_pending.
  * You cannot claim your own report.
  * One claim per user per report, ever (the database enforces it). A rejected claimant cannot try again.
  * Approving a claim resolves the report and rejects the other pending claims (they are kept, not deleted).
  * Rejecting the last pending claim returns a claim_pending report to open.
"""
from core.errors import AppError
from services.report_service import ReportNotFound

CLAIMABLE_STATUSES = ("open", "claim_pending")
DECISIONS = {"approve": "approved", "reject": "rejected"}
AUTO_REJECT_NOTE = "Another claim for this item was approved."


class CannotClaimOwnReport(AppError):
    def __init__(self):
        super().__init__(403, "cannot_claim_own_report", "You can’t claim your own report.")


class ReportNotClaimable(AppError):
    def __init__(self, message: str):
        super().__init__(409, "report_not_claimable", message)


class ClaimAlreadyExists(AppError):
    def __init__(self):
        super().__init__(409, "claim_already_exists", "You have already claimed this item.")


class ClaimNotFound(AppError):
    def __init__(self):
        super().__init__(404, "claim_not_found", "Claim not found.")


class NotReportOwner(AppError):
    def __init__(self):
        super().__init__(403, "forbidden", "Only the person who posted the report can review its claims.")


class ClaimAlreadyReviewed(AppError):
    def __init__(self, status: str):
        super().__init__(409, "claim_already_reviewed", f"This claim was already {status}.")


class ClaimConflict(AppError):
    def __init__(self):
        super().__init__(409, "claim_conflict", "Another claim for this item was just approved. Please reload.")


def check_claimable(report: dict | None, claimant_id: int) -> None:
    """Raise unless `claimant_id` may claim this report right now. Order matters: hide first, then explain."""
    if report is None or (report["status"] == "closed" and report["user_id"] != claimant_id):
        raise ReportNotFound()  # closed reports look non-existent to everyone except their owner
    if report["user_id"] == claimant_id:
        raise CannotClaimOwnReport()
    if report["report_type"] != "found":
        raise ReportNotClaimable("Only found items can be claimed.")
    if report["status"] not in CLAIMABLE_STATUSES:
        raise ReportNotClaimable("This item is no longer available to claim.")


def check_reviewable(claim: dict | None, report: dict | None, owner_id: int) -> None:
    """Raise unless `owner_id` may review this claim now. Run again inside the transaction, after locking."""
    if claim is None or report is None:
        raise ClaimNotFound()
    if report["user_id"] != owner_id:
        raise NotReportOwner()
    if claim["status"] != "pending":
        raise ClaimAlreadyReviewed(claim["status"])
