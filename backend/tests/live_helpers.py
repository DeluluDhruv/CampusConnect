"""Shared helpers for the live (real MySQL) test files. Every account is created with a random e-mail address
`live-<hex>@example.test`; cleanup removes ONLY rows belonging to the accounts a test created."""
import uuid
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from conftest import CSRF_HEADERS
from core.config import load_settings
from main import create_app

PASSWORD = "a-good-password"


def make_live_fixture(extra_cleanup=None):
    @pytest.fixture
    def live(live_database, tmp_path):
        with live_database.connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = 'reports' AND column_name = 'verification_question'")
            if cur.fetchone()[0] < 1:
                pytest.skip("migrations 001 to 003 have not all been applied")
        settings = replace(load_settings(), upload_dir=tmp_path / "photos")
        emails: list[str] = []

        class Live:
            db = live_database
            photos_dir = tmp_path / "photos"

            @staticmethod
            def app(database=None):
                return create_app(settings, database=database or live_database)

            @staticmethod
            def anon(app=None):
                return TestClient(app or Live.app(), headers=CSRF_HEADERS)

            @staticmethod
            def user(name="Live", app=None):
                email = f"live-{uuid.uuid4().hex[:10]}@example.test"
                emails.append(email)
                c = TestClient(app or Live.app(), headers=CSRF_HEADERS)
                assert c.post("/api/auth/register", json={"display_name": name, "email": email, "password": PASSWORD}).status_code == 201
                c.email = email
                return c

            @staticmethod
            def login(email, app=None):
                c = TestClient(app or Live.app(), headers=CSRF_HEADERS)
                r = c.post("/api/auth/login", json={"email": email, "password": PASSWORD})
                return c, r

            @staticmethod
            def expire_sessions(email):
                with live_database.transaction() as conn:
                    conn.cursor().execute("UPDATE sessions SET expires_at = UTC_TIMESTAMP() - INTERVAL 1 HOUR "
                                          "WHERE user_id = (SELECT id FROM users WHERE email = %s)", (email,))

        yield Live
        with live_database.transaction() as conn:
            cur = conn.cursor()
            for e in emails:
                cur.execute("DELETE FROM claims WHERE claimant_id = (SELECT id FROM users WHERE email = %s) "
                            "OR report_id IN (SELECT id FROM reports WHERE user_id = (SELECT id FROM users WHERE email = %s))", (e, e))
                cur.execute("DELETE FROM reports WHERE user_id = (SELECT id FROM users WHERE email = %s)", (e,))
                cur.execute("DELETE FROM users WHERE email = %s", (e,))   # sessions go with the user (ON DELETE CASCADE)
    return live
