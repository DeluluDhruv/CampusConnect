"""MySQL implementation of AuthStore. All SQL for accounts and sessions lives here.

Every query passes values as parameters (%s), never by pasting text into the SQL string.
NOT YET VERIFIED against a live MySQL: the database is not set up (see docs/PROJECT_AUDIT.md, known issues).
"""
import logging
from datetime import datetime

import mysql.connector
from mysql.connector import errorcode

from db.connection import Database, db_errors as _db_errors
from services.auth_service import EmailTaken

log = logging.getLogger("campusconnect.auth")

USER_COLUMNS = "id, email, password_hash, display_name, role, is_active"


class MySQLAuthStore:
    def __init__(self, db: Database):
        self.db = db

    def create_user_with_session(self, *, email: str, password_hash: str, display_name: str,
                                 token_hash: str, expires_at: datetime) -> dict:
        with _db_errors():
            try:
                with self.db.transaction() as conn:  # both inserts succeed together or neither is saved
                    cur = conn.cursor(dictionary=True)
                    cur.execute("INSERT INTO users (email, password_hash, display_name) VALUES (%s, %s, %s)",
                                (email, password_hash, display_name))
                    user_id = cur.lastrowid
                    cur.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
                                (token_hash, user_id, expires_at))
                    cur.execute(f"SELECT {USER_COLUMNS} FROM users WHERE id = %s", (user_id,))
                    return cur.fetchone()
            except mysql.connector.IntegrityError as exc:
                if getattr(exc, "errno", None) == errorcode.ER_DUP_ENTRY:  # the UNIQUE index on email fired
                    raise EmailTaken() from None
                raise

    def get_user_by_email(self, email: str) -> dict | None:
        with _db_errors(), self.db.connection() as conn:
            cur = conn.cursor(dictionary=True)
            cur.execute(f"SELECT {USER_COLUMNS} FROM users WHERE email = %s", (email,))
            return cur.fetchone()

    def create_session(self, *, token_hash: str, user_id: int, expires_at: datetime) -> None:
        with _db_errors(), self.db.transaction() as conn:
            conn.cursor().execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
                                  (token_hash, user_id, expires_at))

    def get_session(self, token_hash: str) -> dict | None:
        with _db_errors(), self.db.connection() as conn:
            cur = conn.cursor(dictionary=True)
            cur.execute(
                "SELECT s.expires_at, u.id, u.email, u.password_hash, u.display_name, u.role, u.is_active "
                "FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = %s", (token_hash,))
            row = cur.fetchone()
        if row is None:
            return None
        expires_at = row.pop("expires_at")
        return {"expires_at": expires_at, "user": row}

    def delete_session(self, token_hash: str) -> None:
        with _db_errors(), self.db.transaction() as conn:
            conn.cursor().execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash,))

    def update_password_hash(self, user_id: int, password_hash: str) -> None:
        with _db_errors(), self.db.transaction() as conn:
            conn.cursor().execute("UPDATE users SET password_hash = %s WHERE id = %s", (password_hash, user_id))
