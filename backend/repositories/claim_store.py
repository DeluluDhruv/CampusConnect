"""MySQL implementation of the claim store. All claim SQL lives here, always with %s parameters.

Safety against two people acting at once: every write runs in ONE transaction that first LOCKS the report row
(SELECT ... FOR UPDATE) and then the claim row, always in that order (so two requests cannot deadlock). The rules are
re-checked after the locks are held. The database constraints are the final backstop: one claim per user per report
and at most one approved claim per report.

NOT YET VERIFIED against a live MySQL (docs/PROJECT_AUDIT.md, known issues K1 to K3).
"""
import mysql.connector
from mysql.connector import errorcode

from db.connection import Database, db_errors as _db_errors
from services.claim_rules import (
    AUTO_REJECT_NOTE, ClaimAlreadyExists, ClaimConflict, ClaimNotFound, check_claimable, check_reviewable,
)

CLAIM_SELECT = (
    "SELECT c.id, c.report_id, c.claimant_id, c.message, c.status, c.review_note, c.created_at, c.reviewed_at, "
    "r.title AS report_title, r.report_type, r.status AS report_status, r.user_id AS owner_id, u.display_name AS claimant_name, "
    "u.contact_info AS claimant_contact, o.display_name AS owner_name, o.contact_info AS owner_contact "
    "FROM claims c JOIN reports r ON r.id = c.report_id JOIN users u ON u.id = c.claimant_id JOIN users o ON o.id = r.user_id"
)


def build_claim_filters(*, claimant_id=None, owner_id=None, status=None, report_id=None) -> tuple[str, list]:
    clauses, params = [], []
    if claimant_id is not None:
        clauses.append("c.claimant_id = %s")
        params.append(claimant_id)
    if owner_id is not None:
        clauses.append("r.user_id = %s")
        params.append(owner_id)
    if status:
        clauses.append("c.status = %s")
        params.append(status)
    if report_id:
        clauses.append("c.report_id = %s")
        params.append(report_id)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


class MySQLClaimStore:
    def __init__(self, db: Database):
        self.db = db

    @staticmethod
    def _fetch_claim(cur, claim_id: int) -> dict | None:
        cur.execute(f"{CLAIM_SELECT} WHERE c.id = %s", (claim_id,))
        return cur.fetchone()

    def submit_claim(self, *, report_id: int, claimant_id: int, message: str) -> dict:
        with _db_errors(), self.db.transaction() as conn:
            cur = conn.cursor(dictionary=True)
            cur.execute("SELECT id, user_id, report_type, status FROM reports WHERE id = %s FOR UPDATE", (report_id,))
            check_claimable(cur.fetchone(), claimant_id)  # decided under the lock, so nobody can change it meanwhile
            try:
                cur.execute("INSERT INTO claims (report_id, claimant_id, message) VALUES (%s, %s, %s)",
                            (report_id, claimant_id, message))
            except mysql.connector.IntegrityError as exc:
                if getattr(exc, "errno", None) == errorcode.ER_DUP_ENTRY:  # UNIQUE (report_id, claimant_id)
                    raise ClaimAlreadyExists() from None
                raise
            claim_id = cur.lastrowid
            cur.execute("UPDATE reports SET status = 'claim_pending' WHERE id = %s AND status = 'open'", (report_id,))
            return self._fetch_claim(cur, claim_id)

    def get_claim(self, claim_id: int) -> dict | None:
        with _db_errors(), self.db.connection() as conn:
            return self._fetch_claim(conn.cursor(dictionary=True), claim_id)

    def _list(self, *, where: str, params: list, page: int, page_size: int) -> tuple[list[dict], int]:
        with _db_errors(), self.db.connection() as conn:
            cur = conn.cursor(dictionary=True)
            cur.execute("SELECT COUNT(*) AS n FROM claims c JOIN reports r ON r.id = c.report_id" + where, params)
            total = cur.fetchone()["n"]
            cur.execute(f"{CLAIM_SELECT}{where} ORDER BY c.created_at DESC, c.id DESC LIMIT %s OFFSET %s",
                        [*params, page_size, (page - 1) * page_size])
            return cur.fetchall(), total

    def list_for_claimant(self, *, claimant_id: int, filters: dict, page: int, page_size: int):
        where, params = build_claim_filters(claimant_id=claimant_id, **filters)
        return self._list(where=where, params=params, page=page, page_size=page_size)

    def list_for_owner(self, *, owner_id: int, filters: dict, page: int, page_size: int):
        where, params = build_claim_filters(owner_id=owner_id, **filters)
        return self._list(where=where, params=params, page=page, page_size=page_size)

    def review_claim(self, *, claim_id: int, owner_id: int, decision: str, note: str | None) -> dict:
        """decision is 'approved' or 'rejected'. Runs entirely inside one transaction (see the module docstring)."""
        assert decision in ("approved", "rejected")
        with _db_errors(), self.db.transaction() as conn:
            cur = conn.cursor(dictionary=True)
            cur.execute("SELECT report_id FROM claims WHERE id = %s", (claim_id,))  # no lock yet: we only learn which report
            found = cur.fetchone()
            if found is None:
                raise ClaimNotFound()
            report_id = found["report_id"]
            cur.execute("SELECT id, user_id, report_type, status FROM reports WHERE id = %s FOR UPDATE", (report_id,))  # lock 1: report
            report = cur.fetchone()
            cur.execute("SELECT id, status FROM claims WHERE id = %s FOR UPDATE", (claim_id,))                           # lock 2: claim
            claim = cur.fetchone()
            check_reviewable(claim, report, owner_id)  # re-checked now that nobody else can change them

            try:
                cur.execute(
                    "UPDATE claims SET status = %s, reviewed_by = %s, reviewed_at = UTC_TIMESTAMP(), review_note = %s "
                    "WHERE id = %s AND status = 'pending'", (decision, owner_id, note, claim_id))
                if cur.rowcount != 1:
                    raise ClaimConflict()
                if decision == "approved":
                    # The item has its rightful owner: reject the other pending claims (kept, with a note) and resolve the report.
                    cur.execute(
                        "UPDATE claims SET status = 'rejected', reviewed_by = %s, reviewed_at = UTC_TIMESTAMP(), review_note = %s "
                        "WHERE report_id = %s AND id <> %s AND status = 'pending'", (owner_id, AUTO_REJECT_NOTE, report_id, claim_id))
                    cur.execute("UPDATE reports SET status = 'resolved', resolved_at = NOW() "
                                "WHERE id = %s AND status IN ('open', 'claim_pending')", (report_id,))
                    if cur.rowcount != 1:
                        raise ClaimConflict()
                else:
                    cur.execute("SELECT COUNT(*) AS n FROM claims WHERE report_id = %s AND status = 'pending'", (report_id,))
                    if cur.fetchone()["n"] == 0:  # nobody is waiting any more: the item can be claimed again
                        cur.execute("UPDATE reports SET status = 'open' WHERE id = %s AND status = 'claim_pending'", (report_id,))
            except mysql.connector.IntegrityError as exc:
                if getattr(exc, "errno", None) == errorcode.ER_DUP_ENTRY:  # UNIQUE (approved_report_id): a second approval
                    raise ClaimConflict() from None
                raise
            return self._fetch_claim(cur, claim_id)
