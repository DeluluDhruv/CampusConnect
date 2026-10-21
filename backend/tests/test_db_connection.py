import logging

import pytest

from core.config import DatabaseSettings
from db.connection import Database, DatabaseUnavailable

SECRET = "pw-should-never-appear"


def test_unconfigured_database_reports_clearly():
    with pytest.raises(DatabaseUnavailable) as err:
        Database(None).ping()
    assert "not configured" in str(err.value)


def test_unreachable_server_gives_safe_error_and_no_secret_in_logs(caplog):
    # Port 1 on localhost has no MySQL, so the connection is refused quickly. No MySQL server is needed here.
    db = Database(DatabaseSettings(host="127.0.0.1", port=1, name="x", user="someone", password=SECRET, connect_timeout=1))
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(DatabaseUnavailable) as err:
            db.ping()
    assert err.value.status_code == 503
    assert SECRET not in str(err.value) and SECRET not in caplog.text and "someone" not in caplog.text


class FakeConn:
    def __init__(self):
        self.events = []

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


def make_db(conn):
    db = Database(DatabaseSettings(host="h", port=1, name="n", user="u", password="p"))
    db._pool = FakePool(conn)
    return db


def test_transaction_commits_and_returns_connection():
    conn = FakeConn()
    with make_db(conn).transaction():
        pass
    assert conn.events == ["commit", "close"]


def test_transaction_rolls_back_on_error_and_still_returns_connection():
    conn = FakeConn()
    with pytest.raises(ValueError):
        with make_db(conn).transaction():
            raise ValueError("boom")
    assert conn.events == ["rollback", "close"]


def test_plain_connection_is_returned_even_on_error():
    conn = FakeConn()
    with pytest.raises(ValueError):
        with make_db(conn).connection():
            raise ValueError("boom")
    assert conn.events == ["close"]
