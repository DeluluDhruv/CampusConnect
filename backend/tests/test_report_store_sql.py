"""Checks the SQL the report store BUILDS and how it behaves, using fake cursors. It does not run SQL on MySQL
(the live versions are in test_live_reports.py and are skipped until the database is set up)."""
from datetime import date

import mysql.connector
import pytest
from mysql.connector import errorcode

from core.config import DatabaseSettings
from core.errors import AppError
from db.connection import Database
from repositories.report_store import MySQLReportStore, _like_pattern, build_list_query

TODAY = date(2030, 6, 15)


def test_no_filters_means_public_list_without_closed_reports():
    where, params = build_list_query()
    assert where == " WHERE status <> 'closed'" and params == []


def test_owner_listing_includes_closed_reports_and_is_scoped_to_the_owner():
    where, params = build_list_query(owner_id=7)
    assert where == " WHERE user_id = %s" and params == [7]


def test_every_filter_becomes_a_parameter():
    where, params = build_list_query(q="blue pen", type="lost", category="Electronics", location="Library", status="open",
                                     since=30, today=TODAY)
    assert where.count("%s") == len(params) == 9
    assert params[:5] == ["lost", "Electronics", "Library", "open", date(2030, 5, 16)]
    assert "'closed'" in where


@pytest.mark.parametrize("hostile", ["x'; DROP TABLE reports; --", "' OR '1'='1", "Robert'); DROP TABLE users;--", "\\"])
def test_user_text_never_appears_in_the_sql(hostile):
    where, params = build_list_query(q=hostile, category=hostile, location=hostile, type=hostile, status=hostile)
    for fragment in ("DROP", "OR '1'", "Robert"):
        assert fragment not in where
    assert hostile in params or _like_pattern(hostile.split()[0]) in params


def test_like_wildcards_in_search_words_are_escaped():
    assert _like_pattern("100%") == "%100\\%%"
    assert _like_pattern("a_b") == "%a\\_b%"
    assert _like_pattern("back\\slash") == "%back\\\\slash%"


def test_search_limits_the_number_of_words():
    where, params = build_list_query(q="a b c d e f g h")
    assert where.count("LIKE") == 10 and len(params) == 10  # 5 words x (title + description)


class Cur:
    def __init__(self, conn):
        self.conn, self.rowcount, self.lastrowid = conn, conn.rowcount, 5

    def execute(self, sql, params=()):
        self.conn.executed.append((sql, list(params) if not isinstance(params, tuple) else list(params)))
        if self.conn.fail_with:
            raise self.conn.fail_with

    def fetchone(self):
        return self.conn.row

    def fetchall(self):
        return []


class Conn:
    def __init__(self, rowcount=1, row=None, fail_with=None):
        self.executed, self.rowcount, self.row, self.fail_with, self.events = [], rowcount, row or {"n": 0, "id": 5}, fail_with, []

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
    return MySQLReportStore(db)


DATA = {"report_type": "lost", "title": "T title", "category": "Other", "description": "d" * 12, "location": "Library", "event_date": TODAY}


def test_create_uses_parameters_and_the_given_owner_and_commits():
    conn = Conn()
    store(conn).create(owner_id=3, data=DATA)
    sql, params = conn.executed[0]
    assert sql.startswith("INSERT INTO reports") and sql.count("%s") == len(params) == 10 and params[0] == 3
    assert "T title" not in sql and conn.events == ["commit", "close"]


def test_update_is_scoped_to_the_owner_in_sql():
    conn = Conn(rowcount=1)
    store(conn).update_fields(report_id=9, owner_id=3, fields={"title": "New title"})
    sql, params = conn.executed[0]
    assert "WHERE id = %s AND user_id = %s" in sql and params[-2:] == [9, 3] and "New title" not in sql


def test_update_refuses_columns_outside_the_allow_list():
    with pytest.raises(AssertionError):
        store(Conn()).update_fields(report_id=1, owner_id=1, fields={"user_id": 99})
    with pytest.raises(AssertionError):
        store(Conn()).update_fields(report_id=1, owner_id=1, fields={"status = 'resolved', title": "x"})


def test_status_change_is_conditional_on_the_current_status_and_owner():
    conn = Conn(rowcount=1)
    store(conn).change_status(report_id=4, owner_id=2, new_status="resolved", allowed_from={"open"})
    sql, params = conn.executed[0]
    assert "AND user_id = %s AND status IN (%s)" in sql and "resolved_at = NOW()" in sql and params == ["resolved", 4, 2, "open"]


def test_status_change_that_matches_nothing_returns_none():
    assert store(Conn(rowcount=0)).change_status(report_id=4, owner_id=2, new_status="closed", allowed_from={"open"}) is None


def test_photo_update_is_scoped_to_the_owner():
    conn = Conn(rowcount=0)
    assert store(conn).set_photo(report_id=1, owner_id=2, photo_path="x.jpg") is False
    assert "user_id = %s" in conn.executed[0][0]


def test_list_query_uses_limit_offset_parameters():
    conn = Conn(row={"n": 40})
    store(conn).list(filters={}, page=3, page_size=12)
    count_sql, _ = conn.executed[0]
    list_sql, params = conn.executed[1]
    assert count_sql.startswith("SELECT COUNT(*)") and "LIMIT %s OFFSET %s" in list_sql and params[-2:] == [12, 24]


def test_database_errors_become_safe_503s_and_roll_back():
    conn = Conn(fail_with=mysql.connector.OperationalError(msg="host 10.0.0.5 user secret_user denied", errno=1045))
    with pytest.raises(AppError) as err:
        store(conn).create(owner_id=1, data=DATA)
    assert err.value.status_code == 503 and "10.0.0.5" not in err.value.message and "secret_user" not in err.value.message
    assert "rollback" in conn.events


def test_missing_table_is_reported_as_not_ready():
    conn = Conn(fail_with=mysql.connector.ProgrammingError(msg="no table", errno=errorcode.ER_NO_SUCH_TABLE))
    with pytest.raises(AppError) as err:
        store(conn).get(1)
    assert err.value.code == "database_not_ready"
