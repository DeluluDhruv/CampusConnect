from db.connection import Database, db_errors as _db_errors


class MySQLAccountStore:
    def __init__(self, db: Database):
        self.db = db

    def get_contact(self, user_id: int) -> str | None:
        with _db_errors(), self.db.connection() as conn:
            cur = conn.cursor(dictionary=True)
            cur.execute("SELECT contact_info FROM users WHERE id = %s", (user_id,))
            row = cur.fetchone()
            return row["contact_info"] if row else None

    def set_contact(self, user_id: int, contact_info: str | None) -> None:
        with _db_errors(), self.db.transaction() as conn:
            conn.cursor().execute("UPDATE users SET contact_info = %s WHERE id = %s", (contact_info, user_id))
