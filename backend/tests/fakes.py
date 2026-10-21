"""TEST DOUBLES. These stand in for MySQL in unit tests only. They are NOT an application database and the app
never uses them. They prove our authentication LOGIC works; they do not prove the SQL works (that needs live MySQL).
"""
from datetime import date, datetime, timedelta

from argon2 import PasswordHasher

from services.auth_service import AuthService, EmailTaken
from services.claim_rules import (
    AUTO_REJECT_NOTE, ClaimAlreadyExists, ClaimConflict, ClaimNotFound, check_claimable, check_reviewable,
)

FAST_HASHER = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)  # quick hashing so tests stay fast


class FakeClock:
    def __init__(self):
        self.now = datetime(2030, 1, 1, 12, 0, 0)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)


class FakeAuthStore:
    """In-memory AuthStore. Mirrors the rules the database enforces (unique email)."""

    def __init__(self):
        self.users: dict[int, dict] = {}
        self.sessions: dict[str, dict] = {}
        self._next_id = 1

    def create_user_with_session(self, *, email, password_hash, display_name, token_hash, expires_at):
        if any(u["email"] == email for u in self.users.values()):
            raise EmailTaken()
        row = {"id": self._next_id, "email": email, "password_hash": password_hash,
               "display_name": display_name, "role": "student", "is_active": 1}
        self.users[self._next_id] = row
        self._next_id += 1
        self.sessions[token_hash] = {"user_id": row["id"], "expires_at": expires_at}
        return dict(row)

    def get_user_by_email(self, email):
        return next((dict(u) for u in self.users.values() if u["email"] == email), None)

    def create_session(self, *, token_hash, user_id, expires_at):
        self.sessions[token_hash] = {"user_id": user_id, "expires_at": expires_at}

    def get_session(self, token_hash):
        s = self.sessions.get(token_hash)
        if s is None:
            return None
        return {"expires_at": s["expires_at"], "user": dict(self.users[s["user_id"]])}

    def delete_session(self, token_hash):
        self.sessions.pop(token_hash, None)

    def update_password_hash(self, user_id, password_hash):
        self.users[user_id]["password_hash"] = password_hash


def make_service(store=None, clock=None, hours=168):
    store = store or FakeAuthStore()
    clock = clock or FakeClock()
    return AuthService(store, lifetime=timedelta(hours=hours), hasher=FAST_HASHER, clock=clock), store, clock


class FakeReportStore:
    """In-memory ReportStore. It re-implements the FILTER SEMANTICS in Python so API/service logic can be tested.
    It does NOT test the SQL (see test_report_store_sql.py and the skipped live tests)."""

    def __init__(self):
        self.rows: dict[int, dict] = {}
        self._next = 1
        self.tick = datetime(2030, 1, 1, 9, 0, 0)
        self.fail = None  # set to an exception to simulate a database failure

    def _boom(self):
        if self.fail:
            raise self.fail

    def create(self, *, owner_id, data):
        self._boom()
        self.tick += timedelta(minutes=1)
        row = {"id": self._next, "user_id": owner_id, "photo_path": None, "status": "open", "resolved_at": None,
               "created_at": self.tick, "updated_at": self.tick, "distinguishing_details": None,
               "private_verification_detail": None, **data}
        self.rows[self._next] = row
        self._next += 1
        return dict(row)

    def get(self, report_id):
        self._boom()
        return dict(self.rows[report_id]) if report_id in self.rows else None

    def list(self, *, filters, page, page_size, owner_id=None):
        self._boom()
        items = list(self.rows.values())
        if owner_id is not None:
            items = [r for r in items if r["user_id"] == owner_id]
        else:
            items = [r for r in items if r["status"] != "closed"]
        for key, column in (("type", "report_type"), ("category", "category"), ("location", "location"), ("status", "status")):
            if filters.get(key):
                items = [r for r in items if r[column] == filters[key]]
        if filters.get("since"):
            cutoff = date.today() - timedelta(days=filters["since"])
            items = [r for r in items if r["event_date"] >= cutoff]
        for word in (filters.get("q") or "").split()[:5]:
            items = [r for r in items if word.lower() in r["title"].lower() or word.lower() in r["description"].lower()]
        items.sort(key=lambda r: (r["created_at"], r["id"]), reverse=True)
        total = len(items)
        start = (page - 1) * page_size
        return [dict(r) for r in items[start:start + page_size]], total

    def update_fields(self, *, report_id, owner_id, fields):
        self._boom()
        row = self.rows.get(report_id)
        if row is None or row["user_id"] != owner_id:
            return None
        if row["status"] in ("open", "claim_pending"):
            row.update(fields)
            self.tick += timedelta(minutes=1)
            row["updated_at"] = self.tick
        return dict(row)

    def change_status(self, *, report_id, owner_id, new_status, allowed_from):
        self._boom()
        row = self.rows.get(report_id)
        if row is None or row["user_id"] != owner_id or row["status"] not in allowed_from:
            return None
        row["status"] = new_status
        row["resolved_at"] = self.tick if new_status == "resolved" else None
        return dict(row)

    def list_candidates(self, *, report_type, exclude_user_id, limit):
        self._boom()
        self.reads = getattr(self, "reads", 0) + 1
        rows = [r for r in self.rows.values() if r["report_type"] == report_type and r["status"] in ("open", "claim_pending") and r["user_id"] != exclude_user_id]
        rows.sort(key=lambda r: (r["created_at"], r["id"]), reverse=True)
        public = ("id", "user_id", "report_type", "title", "category", "description", "location", "event_date", "photo_path", "status", "created_at")
        return [{k: r[k] for k in public} for r in rows[:limit]]       # public columns only, like the SQL

    def set_photo(self, *, report_id, owner_id, photo_path):
        self._boom()
        row = self.rows.get(report_id)
        if row is None or row["user_id"] != owner_id:
            return False
        row["photo_path"] = photo_path
        return True


class FakeClaimStore:
    """In-memory ClaimStore working on a FakeReportStore's rows. It uses the SAME rule functions as the MySQL store
    (services/claim_rules.py) and mimics the database constraints (one claim per user per report, one approved per
    report). Single-threaded, so it cannot test real concurrency or SQL (see test_claim_store_sql.py and the skipped live tests)."""

    def __init__(self, report_store: FakeReportStore, names, contacts=None):
        """names[user_id] -> display name. contacts: optional mapping with .get(user_id) -> contact text or None."""
        self.reports, self.names, self.contacts = report_store, names, contacts
        self.claims: dict[int, dict] = {}
        self._next = 1
        self.fail = None

    def _boom(self):
        if self.fail:
            raise self.fail

    def _row(self, claim):
        report = self.reports.rows[claim["report_id"]]
        return {**claim, "report_title": report["title"], "report_type": report["report_type"], "report_status": report["status"],
                "owner_id": report["user_id"], "claimant_name": self.names[claim["claimant_id"]],
                "owner_name": self.names[report["user_id"]], "claimant_contact": self._contact(claim["claimant_id"]),
                "owner_contact": self._contact(report["user_id"])}

    def _contact(self, user_id):
        return self.contacts.get(user_id) if self.contacts is not None else None

    def submit_claim(self, *, report_id, claimant_id, message):
        self._boom()
        report = self.reports.rows.get(report_id)
        check_claimable(report, claimant_id)
        if any(c["report_id"] == report_id and c["claimant_id"] == claimant_id for c in self.claims.values()):
            raise ClaimAlreadyExists()
        self.reports.tick += timedelta(minutes=1)
        claim = {"id": self._next, "report_id": report_id, "claimant_id": claimant_id, "message": message, "status": "pending",
                 "review_note": None, "reviewed_by": None, "created_at": self.reports.tick, "reviewed_at": None}
        self.claims[self._next] = claim
        self._next += 1
        if report["status"] == "open":
            report["status"] = "claim_pending"
        return self._row(claim)

    def get_claim(self, claim_id):
        self._boom()
        return self._row(self.claims[claim_id]) if claim_id in self.claims else None

    def _list(self, rows, filters, page, page_size):
        rows = [r for r in rows if (not filters.get("status") or r["status"] == filters["status"])
                and (not filters.get("report_id") or r["report_id"] == filters["report_id"])]
        rows.sort(key=lambda r: (r["created_at"], r["id"]), reverse=True)
        start = (page - 1) * page_size
        return rows[start:start + page_size], len(rows)

    def list_for_claimant(self, *, claimant_id, filters, page, page_size):
        self._boom()
        return self._list([self._row(c) for c in self.claims.values() if c["claimant_id"] == claimant_id], filters, page, page_size)

    def list_for_owner(self, *, owner_id, filters, page, page_size):
        self._boom()
        return self._list([r for r in map(self._row, self.claims.values()) if r["owner_id"] == owner_id], filters, page, page_size)

    def review_claim(self, *, claim_id, owner_id, decision, note):
        self._boom()
        claim = self.claims.get(claim_id)
        if claim is None:
            raise ClaimNotFound()
        report = self.reports.rows[claim["report_id"]]
        check_reviewable(claim, report, owner_id)
        self.reports.tick += timedelta(minutes=1)
        claim.update(status=decision, reviewed_by=owner_id, reviewed_at=self.reports.tick, review_note=note)
        if decision == "approved":
            others = [c for c in self.claims.values() if c["report_id"] == report["id"] and c["id"] != claim_id]
            if any(c["status"] == "approved" for c in others):
                raise ClaimConflict()  # what the UNIQUE (approved_report_id) index would do
            for c in others:
                if c["status"] == "pending":
                    c.update(status="rejected", reviewed_by=owner_id, reviewed_at=self.reports.tick, review_note=AUTO_REJECT_NOTE)
            report["status"], report["resolved_at"] = "resolved", self.reports.tick
        elif not any(c["status"] == "pending" for c in self.claims.values() if c["report_id"] == report["id"]):
            if report["status"] == "claim_pending":
                report["status"] = "open"
        return self._row(claim)


class FakeAccountStore:
    """In-memory AccountStore working on a FakeAuthStore's user rows (so a contact set here shows up in claims)."""

    def __init__(self, users: dict[int, dict]):
        self.users = users
        self.fail = None

    def get_contact(self, user_id):
        if self.fail:
            raise self.fail
        return self.users[user_id].get("contact_info")

    def set_contact(self, user_id, contact_info):
        if self.fail:
            raise self.fail
        self.users[user_id]["contact_info"] = contact_info


class ContactsView:
    """Lets FakeClaimStore read contacts from the same user rows the FakeAccountStore writes."""

    def __init__(self, users: dict[int, dict]):
        self.users = users

    def get(self, user_id):
        return self.users[user_id].get("contact_info")
