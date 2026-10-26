import re
from datetime import date, timedelta

from core.constants import MAX_SEARCH_WORDS
from db.connection import Database, db_errors as _db_errors

COLUMNS = (
    "id, user_id, report_type, title, category, description, distinguishing_details, "
    "private_verification_detail, verification_question, location, event_date, photo_path, status, resolved_at, created_at, updated_at"
)
LIST_COLUMNS = (
    "id, user_id, report_type, title, category, description, location, event_date, photo_path, status, created_at"
)


def _like_pattern(word: str) -> str:
    return "%" + re.sub(r"([\\%_])", r"\\\1", word) + "%"


def build_list_query(
    *,
    q=None,
    type=None,
    category=None,
    location=None,
    status=None,
    since=None,
    owner_id=None,
    include_closed=False,
    today: date | None = None,
):
    clauses, params = [], []
    if owner_id is not None:
        clauses.append("user_id = %s")
        params.append(owner_id)
    elif not include_closed:
        clauses.append("status <> 'closed'")
    if type:
        clauses.append("report_type = %s")
        params.append(type)
    if category:
        clauses.append("category = %s")
        params.append(category)
    if location:
        clauses.append("location = %s")
        params.append(location)
    if status:
        clauses.append("status = %s")
        params.append(status)
    if since:
        clauses.append("event_date >= %s")
        params.append((today or date.today()) - timedelta(days=since))
    for word in (q or "").split()[:MAX_SEARCH_WORDS]:
        clauses.append("(title LIKE %s ESCAPE '\\\\' OR description LIKE %s ESCAPE '\\\\')")
        params.extend([_like_pattern(word)] * 2)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


class MySQLReportStore:
    def __init__(self, db: Database):
        self.db = db

    def create(self, *, owner_id: int, data: dict) -> dict:
        with _db_errors(), self.db.transaction() as conn:
            cur = conn.cursor(dictionary=True)
            cur.execute(
                "INSERT INTO reports (user_id, report_type, title, category, description, distinguishing_details, "
                "private_verification_detail, verification_question, location, event_date) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    owner_id,
                    data["report_type"],
                    data["title"],
                    data["category"],
                    data["description"],
                    data.get("distinguishing_details"),
                    data.get("private_verification_detail"),
                    data.get("verification_question"),
                    data["location"],
                    data["event_date"],
                ),
            )
            cur.execute(f"SELECT {COLUMNS} FROM reports WHERE id = %s", (cur.lastrowid,))
            return cur.fetchone()

    def get(self, report_id: int) -> dict | None:
        with _db_errors(), self.db.connection() as conn:
            cur = conn.cursor(dictionary=True)
            cur.execute(f"SELECT {COLUMNS} FROM reports WHERE id = %s", (report_id,))
            return cur.fetchone()

    def list(self, *, filters: dict, page: int, page_size: int, owner_id: int | None = None) -> tuple[list[dict], int]:
        where, params = build_list_query(owner_id=owner_id, **filters)
        with _db_errors(), self.db.connection() as conn:
            cur = conn.cursor(dictionary=True)
            cur.execute("SELECT COUNT(*) AS n FROM reports" + where, params)
            total = cur.fetchone()["n"]
            cur.execute(
                f"SELECT {LIST_COLUMNS} FROM reports{where} ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
                [*params, page_size, (page - 1) * page_size],
            )
            return cur.fetchall(), total

    def update_fields(self, *, report_id: int, owner_id: int, fields: dict) -> dict | None:
        allowed = {
            "title",
            "category",
            "description",
            "location",
            "event_date",
            "distinguishing_details",
            "private_verification_detail",
            "verification_question",
        }
        assert set(fields) <= allowed, "update_fields received a column that may not be edited"
        assignments = ", ".join(f"{name} = %s" for name in fields)
        with _db_errors(), self.db.transaction() as conn:
            cur = conn.cursor(dictionary=True)
            cur.execute(
                f"UPDATE reports SET {assignments} WHERE id = %s AND user_id = %s AND status IN ('open', 'claim_pending')",
                [*fields.values(), report_id, owner_id],
            )
            if cur.rowcount == 0 and not self._exists_for(cur, report_id, owner_id):
                return None
            cur.execute(f"SELECT {COLUMNS} FROM reports WHERE id = %s", (report_id,))
            return cur.fetchone()

    @staticmethod
    def _exists_for(cur, report_id, owner_id) -> bool:
        cur.execute("SELECT 1 FROM reports WHERE id = %s AND user_id = %s", (report_id, owner_id))
        return cur.fetchone() is not None

    def change_status(self, *, report_id: int, owner_id: int, new_status: str, allowed_from: set[str]) -> dict | None:
        if not allowed_from:
            return None
        placeholders = ", ".join(["%s"] * len(allowed_from))
        resolved_sql = "NOW()" if new_status == "resolved" else "NULL"
        with _db_errors(), self.db.transaction() as conn:
            cur = conn.cursor(dictionary=True)
            cur.execute(
                f"UPDATE reports SET status = %s, resolved_at = {resolved_sql} "
                f"WHERE id = %s AND user_id = %s AND status IN ({placeholders})",
                [new_status, report_id, owner_id, *sorted(allowed_from)],
            )
            if cur.rowcount == 0:
                return None
            cur.execute(f"SELECT {COLUMNS} FROM reports WHERE id = %s", (report_id,))
            return cur.fetchone()

    def list_candidates(self, *, report_type: str, exclude_user_id: int, limit: int) -> list[dict]:
        with _db_errors(), self.db.connection() as conn:
            cur = conn.cursor(dictionary=True)
            cur.execute(
                "SELECT id, user_id, report_type, title, category, description, location, event_date, photo_path, status, created_at "
                "FROM reports WHERE report_type = %s AND status IN ('open', 'claim_pending') AND user_id <> %s "
                "ORDER BY created_at DESC, id DESC LIMIT %s",
                (report_type, exclude_user_id, limit),
            )
            return cur.fetchall()

    def set_photo(self, *, report_id: int, owner_id: int, photo_path: str | None) -> bool:
        with _db_errors(), self.db.transaction() as conn:
            cur = conn.cursor()
            cur.execute(
                "UPDATE reports SET photo_path = %s WHERE id = %s AND user_id = %s", (photo_path, report_id, owner_id)
            )
            return cur.rowcount > 0
