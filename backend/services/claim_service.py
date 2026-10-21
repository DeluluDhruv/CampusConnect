"""The claims workflow: submitting, viewing and reviewing. No SQL, no HTTP (so it is unit-testable without a database).

Who may see a claim: its claimant and the owner of the reported item. Anyone else gets "not found" (we do not
even confirm that the claim exists). Only the report owner may review. All identities come from the session.
"""
import math
from typing import Protocol

from core.errors import AppError
from schemas.claims import ClaimCreate, ClaimQuery, ClaimReview
from services.claim_rules import DECISIONS, ClaimAlreadyReviewed, ClaimNotFound, NotReportOwner
from services.report_service import NotYourReport, ReportNotFound, ReportStore


class ClaimStore(Protocol):
    def submit_claim(self, *, report_id: int, claimant_id: int, message: str) -> dict: ...
    def get_claim(self, claim_id: int) -> dict | None: ...
    def list_for_claimant(self, *, claimant_id: int, filters: dict, page: int, page_size: int) -> tuple[list[dict], int]: ...
    def list_for_owner(self, *, owner_id: int, filters: dict, page: int, page_size: int) -> tuple[list[dict], int]: ...
    def review_claim(self, *, claim_id: int, owner_id: int, decision: str, note: str | None) -> dict: ...


def claim_view(row: dict, viewer: dict) -> dict:
    """The only place claim rows become API data. Private ids and contact details are never included."""
    is_owner = viewer["id"] == row["owner_id"]
    out = {
        "id": row["id"], "role": "owner" if is_owner else "claimant",
        "report": {"id": row["report_id"], "title": row["report_title"], "report_type": row["report_type"], "status": row["report_status"]},
        "message": row["message"], "status": row["status"], "review_note": row.get("review_note"),
        "created_at": row["created_at"], "reviewed_at": row.get("reviewed_at"), "claimant": None, "counterparty": None,
    }
    if is_owner:
        out["claimant"] = {"display_name": row["claimant_name"]}  # name only: no email, no contact details
    if row["status"] == "approved":
        # Contact is revealed only after approval, and only to the other party. Before that (pending, rejected) it never leaves the database.
        if is_owner:
            out["counterparty"] = {"display_name": row["claimant_name"], "contact_info": row.get("claimant_contact")}
        else:
            out["counterparty"] = {"display_name": row["owner_name"], "contact_info": row.get("owner_contact")}
    return out


class ClaimService:
    def __init__(self, store: ClaimStore, reports: ReportStore):
        self.store, self.reports = store, reports

    def _page(self, rows: list[dict], total: int, viewer: dict, query: ClaimQuery) -> dict:
        return {"items": [claim_view(r, viewer) for r in rows], "page": query.page, "page_size": query.page_size,
                "total": total, "total_pages": math.ceil(total / query.page_size)}

    @staticmethod
    def _filters(query: ClaimQuery) -> dict:
        return {"status": query.status, "report_id": query.report_id}

    def submit(self, user: dict, report_id: int, body: ClaimCreate) -> dict:
        row = self.store.submit_claim(report_id=report_id, claimant_id=user["id"], message=body.message)
        return claim_view(row, user)

    def list_mine(self, user: dict, query: ClaimQuery) -> dict:
        rows, total = self.store.list_for_claimant(claimant_id=user["id"], filters=self._filters(query), page=query.page, page_size=query.page_size)
        return self._page(rows, total, user, query)

    def list_incoming(self, user: dict, query: ClaimQuery) -> dict:
        rows, total = self.store.list_for_owner(owner_id=user["id"], filters=self._filters(query), page=query.page, page_size=query.page_size)
        return self._page(rows, total, user, query)

    def list_for_report(self, user: dict, report_id: int, query: ClaimQuery) -> dict:
        report = self.reports.get(report_id)
        if report is None or (report["status"] == "closed" and report["user_id"] != user["id"]):
            raise ReportNotFound()
        if report["user_id"] != user["id"]:
            raise NotYourReport()  # only the owner sees the claims on a report
        filters = {**self._filters(query), "report_id": report_id}
        rows, total = self.store.list_for_owner(owner_id=user["id"], filters=filters, page=query.page, page_size=query.page_size)
        return self._page(rows, total, user, query)

    def _visible(self, user: dict, claim_id: int) -> dict:
        row = self.store.get_claim(claim_id)
        if row is None or user["id"] not in (row["claimant_id"], row["owner_id"]):
            raise ClaimNotFound()  # strangers cannot tell whether a claim exists
        return row

    def get(self, user: dict, claim_id: int) -> dict:
        return claim_view(self._visible(user, claim_id), user)

    def review(self, user: dict, claim_id: int, body: ClaimReview) -> dict:
        row = self._visible(user, claim_id)
        if user["id"] != row["owner_id"]:
            raise NotReportOwner()  # the claimant can see their claim but cannot decide it
        if row["status"] != "pending":
            raise ClaimAlreadyReviewed(row["status"])
        updated = self.store.review_claim(claim_id=claim_id, owner_id=user["id"], decision=DECISIONS[body.decision], note=body.note)
        return claim_view(updated, user)
