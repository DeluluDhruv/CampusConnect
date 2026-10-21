"""Checks the SQL and transaction behaviour of the claim store with a SCRIPTED FAKE CURSOR. This proves the order of
statements (lock the report, then the claim), parameter use, rollback and error mapping. It does NOT run SQL on MySQL
and cannot test real concurrency (the live tests in test_live_claims.py are skipped until the database is set up)."""
import mysql.connector
import pytest
from mysql.connector import errorcode

from core.config import DatabaseSettings
from core.errors import AppError
from db.connection import Database
from repositories.claim_store import MySQLClaimStore, build_claim_filters
from services.claim_rules import (
    AUTO_REJECT_NOTE, CannotClaimOwnReport, ClaimAlreadyExists, ClaimAlreadyReviewed, ClaimConflict, ClaimNotFound, NotReportOwner,
    ReportNotClaimable,
)
from services.report_service import ReportNotFound

FOUND = {"id": 5, "user_id": 10, "report_type": "found", "status": "open"}
RESULT_ROW = {"id": 77, "status": "pending"}


class Cur:
    def __init__(self, conn):
        self.conn, self.lastrowid = conn, 77

    @property
    def rowcount(self):
        return self.conn.last_rowcount

    def execute(self, sql, params=()):
        self.conn.executed.append((" ".join(sql.split()), list(params)))
        self.conn.last_rowcount = self.conn.rowcounts.pop(0) if self.conn.rowcounts else 1
        for needle, exc in self.conn.fail_on.items():
            if needle in sql:
                raise exc

    def fetchone(self):
        return self.conn.fetch.pop(0) if self.conn.fetch else None

    def fetchall(self):
        return []


class Conn:
    def __init__(self, fetch=(), rowcounts=(), fail_on=None):
        self.executed, self.fetch, self.rowcounts, self.fail_on = [], list(fetch), list(rowcounts), fail_on or {}
        self.events, self.last_rowcount = [], 1

    def cursor(self, dictionary=False):
        return Cur(self)

    def commit(self): self.events.append("commit")
    def rollback(self): self.events.append("rollback")
    def close(self): self.events.append("close")


class Pool:
    def __init__(self, conn): self.conn = conn
    def get_connection(self): return self.conn


def store(conn):
    db = Database(DatabaseSettings(host="h", port=1, name="n", user="u", password="p"))
    db._pool = Pool(conn)
    return MySQLClaimStore(db)


def sqls(conn):
    return [s for s, _ in conn.executed]


# ---------- submitting ----------
def test_submit_locks_the_report_first_then_inserts_with_parameters_and_commits():
    conn = Conn(fetch=[FOUND, RESULT_ROW])
    out = store(conn).submit_claim(report_id=5, claimant_id=2, message="red sticker on the back")
    s = sqls(conn)
    assert out == RESULT_ROW
    assert "FROM reports" in s[0] and s[0].endswith("FOR UPDATE") and conn.executed[0][1] == [5]
    assert s[1].startswith("INSERT INTO claims") and conn.executed[1][1] == [5, 2, "red sticker on the back"]
    assert "UPDATE reports SET status = 'claim_pending' WHERE id = %s AND status = 'open'" in s[2]
    assert conn.events == ["commit", "close"] and all("red sticker" not in q for q in s)


@pytest.mark.parametrize("report,error", [
    (None, ReportNotFound), ({**FOUND, "user_id": 2}, CannotClaimOwnReport), ({**FOUND, "report_type": "lost"}, ReportNotClaimable),
    ({**FOUND, "status": "resolved"}, ReportNotClaimable), ({**FOUND, "status": "closed"}, ReportNotFound),
])
def test_ineligible_reports_are_refused_under_the_lock_and_nothing_is_written(report, error):
    conn = Conn(fetch=[report])
    with pytest.raises(error):
        store(conn).submit_claim(report_id=5, claimant_id=2, message="red sticker on the back")
    assert len(conn.executed) == 1 and conn.events == ["rollback", "close"]


def test_duplicate_claim_maps_to_a_clear_error_and_rolls_back():
    conn = Conn(fetch=[FOUND], fail_on={"INSERT INTO claims": mysql.connector.IntegrityError(msg="Duplicate", errno=errorcode.ER_DUP_ENTRY)})
    with pytest.raises(ClaimAlreadyExists):
        store(conn).submit_claim(report_id=5, claimant_id=2, message="red sticker on the back")
    assert conn.events == ["rollback", "close"] and not any(q.startswith("UPDATE reports") for q in sqls(conn))


# ---------- reviewing ----------
def review_conn(claim_status="pending", owner=10, report_status="claim_pending", **kw):
    fetch = [{"report_id": 5}, {**FOUND, "user_id": owner, "status": report_status}, {"id": 77, "status": claim_status}, RESULT_ROW]
    return Conn(fetch=fetch, **kw)


def test_review_locks_report_before_claim_in_that_order():
    conn = review_conn()
    store(conn).review_claim(claim_id=77, owner_id=10, decision="approved", note=None)
    s = sqls(conn)
    assert s[0].startswith("SELECT report_id FROM claims") and "FOR UPDATE" not in s[0]
    assert "FROM reports" in s[1] and s[1].endswith("FOR UPDATE")
    assert "FROM claims" in s[2] and s[2].endswith("FOR UPDATE")


def test_approval_updates_claim_rejects_others_resolves_report_in_one_transaction():
    conn = review_conn()
    store(conn).review_claim(claim_id=77, owner_id=10, decision="approved", note="Matches")
    s = sqls(conn)
    assert s[3].startswith("UPDATE claims SET status = %s, reviewed_by = %s") and "AND status = 'pending'" in s[3]
    assert conn.executed[3][1] == ["approved", 10, "Matches", 77]
    assert "id <> %s AND status = 'pending'" in s[4] and conn.executed[4][1] == [10, AUTO_REJECT_NOTE, 5, 77]
    assert "UPDATE reports SET status = 'resolved'" in s[5] and "status IN ('open', 'claim_pending')" in s[5]
    assert conn.events == ["commit", "close"]


def test_rejection_reopens_the_report_only_when_no_claim_is_left_pending():
    conn = review_conn()
    conn.fetch.insert(3, {"n": 0})   # count query result, before the final claim fetch
    store(conn).review_claim(claim_id=77, owner_id=10, decision="rejected", note=None)
    assert any("SET status = 'open' WHERE id = %s AND status = 'claim_pending'" in q for q in sqls(conn))
    conn2 = review_conn()
    conn2.fetch.insert(3, {"n": 2})
    store(conn2).review_claim(claim_id=77, owner_id=10, decision="rejected", note=None)
    assert not any("SET status = 'open'" in q for q in sqls(conn2))


@pytest.mark.parametrize("kwargs,error", [
    ({"owner": 99}, NotReportOwner), ({"claim_status": "approved"}, ClaimAlreadyReviewed), ({"claim_status": "rejected"}, ClaimAlreadyReviewed),
])
def test_rules_are_rechecked_under_the_lock_and_nothing_is_written(kwargs, error):
    conn = review_conn(**kwargs)
    with pytest.raises(error):
        store(conn).review_claim(claim_id=77, owner_id=10, decision="approved", note=None)
    assert not any(q.startswith("UPDATE") for q in sqls(conn)) and conn.events == ["rollback", "close"]


def test_missing_claim():
    conn = Conn(fetch=[None])
    with pytest.raises(ClaimNotFound):
        store(conn).review_claim(claim_id=1, owner_id=10, decision="approved", note=None)
    assert len(conn.executed) == 1


def test_a_lost_race_on_the_claim_row_is_a_conflict_not_a_silent_success():
    # Statement order: 3 SELECTs (rowcount unused), then the guarded UPDATE of the claim, which touched no row.
    conn = review_conn(rowcounts=[1, 1, 1, 0])
    with pytest.raises(ClaimConflict):
        store(conn).review_claim(claim_id=77, owner_id=10, decision="approved", note=None)
    assert conn.events == ["rollback", "close"]


def test_a_second_approval_is_stopped_by_the_unique_index_and_rolled_back():
    conn = review_conn(fail_on={"UPDATE claims SET status = %s": mysql.connector.IntegrityError(msg="Duplicate", errno=errorcode.ER_DUP_ENTRY)})
    with pytest.raises(ClaimConflict):
        store(conn).review_claim(claim_id=77, owner_id=10, decision="approved", note=None)
    assert conn.events == ["rollback", "close"]


def test_approving_when_the_report_is_already_finished_is_a_conflict():
    # 3 SELECTs, claim UPDATE (1 row), reject-others UPDATE (0 rows is fine), then the report UPDATE matched nothing.
    conn = review_conn(rowcounts=[1, 1, 1, 1, 0, 0])
    with pytest.raises(ClaimConflict):
        store(conn).review_claim(claim_id=77, owner_id=10, decision="approved", note=None)
    assert conn.events == ["rollback", "close"]


def test_database_errors_become_safe_503s_without_internal_details():
    conn = Conn(fail_on={"SELECT id, user_id": mysql.connector.OperationalError(msg="host 10.0.0.5 user secret", errno=2013)})
    with pytest.raises(AppError) as err:
        store(conn).submit_claim(report_id=5, claimant_id=2, message="red sticker on the back")
    assert err.value.status_code == 503 and "10.0.0.5" not in err.value.message and conn.events == ["rollback", "close"]


def test_only_known_decisions_are_accepted_by_the_store():
    with pytest.raises(AssertionError):
        store(Conn()).review_claim(claim_id=1, owner_id=1, decision="pending'; DROP TABLE claims; --", note=None)


# ---------- list queries ----------
def test_claim_filters_are_parameters_only():
    where, params = build_claim_filters(claimant_id=3, status="pending", report_id=9)
    assert where == " WHERE c.claimant_id = %s AND c.status = %s AND c.report_id = %s" and params == [3, "pending", 9]
    where, params = build_claim_filters(owner_id=4)
    assert where == " WHERE r.user_id = %s" and params == [4]
    assert build_claim_filters() == ("", [])


def test_list_uses_scoped_filters_and_limit_offset():
    conn = Conn(fetch=[{"n": 25}])
    store(conn).list_for_owner(owner_id=4, filters={"status": None, "report_id": None}, page=2, page_size=10)
    assert "r.user_id = %s" in sqls(conn)[0] and sqls(conn)[1].endswith("LIMIT %s OFFSET %s")
    assert conn.executed[1][1] == [4, 10, 10]
