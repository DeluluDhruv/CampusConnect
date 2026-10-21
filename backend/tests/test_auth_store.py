"""Checks how the MySQL store BEHAVES using a fake cursor: parameterised SQL and safe error mapping.
This does not run SQL against MySQL (the live version is in test_live_auth.py and is skipped for now).
"""
from datetime import datetime

import mysql.connector
import pytest
from mysql.connector import errorcode

from core.config import DatabaseSettings
from core.errors import AppError
from db.connection import Database
from repositories.auth_store import MySQLAuthStore
from services.auth_service import EmailTaken

SECRET_HASH = "$argon2id$secret-hash-value"
WHEN = datetime(2030, 1, 1)


class FakeCursor:
    def __init__(self, conn):
        self.conn, self.lastrowid = conn, 7

    def execute(self, sql, params=()):
        self.conn.executed.append((sql, params))
        if self.conn.fail_with is not None:
            raise self.conn.fail_with

    def fetchone(self):
        return {"id": 7, "email": "a@x.test", "password_hash": SECRET_HASH, "display_name": "A", "role": "student", "is_active": 1}


class FakeConn:
    def __init__(self, fail_with=None):
        self.executed, self.fail_with, self.events = [], fail_with, []

    def cursor(self, dictionary=False):
        return FakeCursor(self)

    def commit(self):
        self.events.append("commit")

    def rollback(self):
        self.events.append("rollback")

    def close(self):
        self.events.append("close")


class FakePool:
    def __init__(self, conn):
        self.conn = conn

    def get_connection(self):
        return self.conn


def store_with(conn):
    db = Database(DatabaseSettings(host="h", port=1, name="n", user="u", password="p"))
    db._pool = FakePool(conn)
    return MySQLAuthStore(db)


def create(store):
    return store.create_user_with_session(email="a@x.test", password_hash=SECRET_HASH, display_name="A",
                                          token_hash="t" * 64, expires_at=WHEN)


def test_values_are_passed_as_parameters_never_inside_the_sql_text():
    conn = FakeConn()
    create(store_with(conn))
    for sql, params in conn.executed:
        assert SECRET_HASH not in sql and "a@x.test" not in sql
        assert sql.count("%s") == len(params)
    assert conn.events == ["commit", "close"]  # user and session saved together


def test_duplicate_email_becomes_email_taken_and_is_rolled_back():
    conn = FakeConn(mysql.connector.IntegrityError(msg="Duplicate entry", errno=errorcode.ER_DUP_ENTRY))
    with pytest.raises(EmailTaken):
        create(store_with(conn))
    assert conn.events == ["rollback", "close"]


def test_other_integrity_errors_are_not_mistaken_for_duplicates():
    conn = FakeConn(mysql.connector.IntegrityError(msg="Cannot add foreign key", errno=errorcode.ER_NO_REFERENCED_ROW_2))
    with pytest.raises(AppError) as err:
        create(store_with(conn))
    assert err.value.code == "database_unavailable" and not isinstance(err.value, EmailTaken)


def test_missing_table_gives_a_friendly_not_ready_error():
    conn = FakeConn(mysql.connector.ProgrammingError(msg="Table 'x.sessions' doesn't exist", errno=errorcode.ER_NO_SUCH_TABLE))
    with pytest.raises(AppError) as err:
        store_with(conn).get_session("t" * 64)
    assert err.value.status_code == 503 and err.value.code == "database_not_ready"
    assert "sessions" not in err.value.message  # no internal table names for users
