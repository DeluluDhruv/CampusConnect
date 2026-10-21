"""Tests that need a running MySQL with the schema applied. They skip themselves if MySQL or backend/.env is unavailable.

Every write happens inside a transaction that is ROLLED BACK, so no test data is left in the database.
"""
import mysql.connector
import pytest
from fastapi.testclient import TestClient

from core.config import load_settings
from main import create_app

pytestmark = pytest.mark.live_db
EXPECTED = {"users", "reports", "claims", "help_requests", "help_responses", "schema_migrations"}


def test_db_health_endpoint_reports_connected(live_database):
    c = TestClient(create_app(load_settings(), database=live_database))
    assert c.get("/api/health/db").json() == {"ok": True, "data": {"database": "connected"}}


def test_schema_tables_exist(live_database):
    with live_database.connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE()")
        found = {row[0].lower() for row in cur.fetchall()}
    assert EXPECTED <= found, f"missing: {EXPECTED - found}"


def _user(cur, email="t@example.test"):
    cur.execute("INSERT INTO users (email, password_hash, display_name) VALUES (%s, %s, %s)", (email, "x" * 20, "Test"))
    return cur.lastrowid


def _report(cur, user_id, rtype="found"):
    cur.execute(
        "INSERT INTO reports (user_id, report_type, title, category, description, location, event_date) "
        "VALUES (%s, %s, 'Calculator', 'Electronics', 'blue calculator', 'Library', CURRENT_DATE)",
        (user_id, rtype),
    )
    return cur.lastrowid


def test_duplicate_email_is_rejected_case_insensitively(live_database):
    with live_database.connection() as conn:
        cur = conn.cursor()
        try:
            _user(cur, "dup@example.test")
            with pytest.raises(mysql.connector.IntegrityError):
                _user(cur, "DUP@example.test")
        finally:
            conn.rollback()


def test_report_needs_a_real_user_and_valid_enums(live_database):
    with live_database.connection() as conn:
        cur = conn.cursor()
        try:
            with pytest.raises(mysql.connector.Error):
                _report(cur, 999999999)  # no such user: the foreign key blocks it
            uid = _user(cur)
            with pytest.raises(mysql.connector.Error):
                _report(cur, uid, rtype="stolen")  # not lost/found
        finally:
            conn.rollback()


def test_resolved_report_requires_resolved_at(live_database):
    with live_database.connection() as conn:
        cur = conn.cursor()
        try:
            rid = _report(cur, _user(cur))
            with pytest.raises(mysql.connector.Error):
                cur.execute("UPDATE reports SET status = 'resolved' WHERE id = %s", (rid,))
        finally:
            conn.rollback()


def test_claim_rules(live_database):
    with live_database.connection() as conn:
        cur = conn.cursor()
        try:
            owner, a, b = _user(cur, "o@example.test"), _user(cur, "a@example.test"), _user(cur, "b@example.test")
            rid = _report(cur, owner)
            insert = "INSERT INTO claims (report_id, claimant_id, message) VALUES (%s, %s, 'blue sticker')"
            cur.execute(insert, (rid, a))
            claim_a = cur.lastrowid
            with pytest.raises(mysql.connector.IntegrityError):
                cur.execute(insert, (rid, a))  # the same user cannot claim twice
            cur.execute(insert, (rid, b))
            claim_b = cur.lastrowid
            approve = "UPDATE claims SET status='approved', reviewed_by=%s, reviewed_at=NOW() WHERE id=%s"
            cur.execute(approve, (owner, claim_a))
            with pytest.raises(mysql.connector.IntegrityError):
                cur.execute(approve, (owner, claim_b))  # only ONE approved claim per report
            with pytest.raises(mysql.connector.Error):
                cur.execute("UPDATE claims SET status='rejected' WHERE id=%s", (claim_b,))  # a decision needs a reviewer
        finally:
            conn.rollback()


def test_users_with_reports_cannot_be_deleted(live_database):
    with live_database.connection() as conn:
        cur = conn.cursor()
        try:
            uid = _user(cur)
            _report(cur, uid)
            with pytest.raises(mysql.connector.IntegrityError):
                cur.execute("DELETE FROM users WHERE id = %s", (uid,))
        finally:
            conn.rollback()


def test_transaction_helper_rolls_back_on_error(live_database):
    with pytest.raises(RuntimeError):
        with live_database.transaction() as conn:
            conn.cursor().execute(
                "INSERT INTO users (email, password_hash, display_name) VALUES ('rb@example.test', %s, 'RB')", ("x" * 20,))
            raise RuntimeError("fail after write")
    with live_database.connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM users WHERE email = 'rb@example.test'")
        assert cur.fetchone()[0] == 0
