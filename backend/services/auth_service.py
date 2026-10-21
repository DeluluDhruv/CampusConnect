"""Authentication rules, kept free of SQL and HTTP so they can be unit-tested without a database.

The service talks to a "store" (the database layer) through four methods; see AuthStore. Tests give it a
small in-memory stand-in; the real app gives it MySQLAuthStore.
"""
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Protocol

from argon2 import PasswordHasher

from core.errors import AppError
from core.security import (
    default_hasher, hash_password, hash_token, needs_rehash, new_session_token, verify_password,
)


class InvalidCredentials(AppError):
    def __init__(self):  # same message for "no such email" and "wrong password" so attackers learn nothing
        super().__init__(401, "invalid_credentials", "Incorrect email or password.")


class EmailTaken(AppError):
    def __init__(self):
        super().__init__(409, "email_taken", "An account with this email already exists.")


class NotAuthenticated(AppError):
    def __init__(self):
        super().__init__(401, "not_authenticated", "Please log in to continue.")


class AuthStore(Protocol):
    """What the service needs from the database layer."""

    def create_user_with_session(self, *, email: str, password_hash: str, display_name: str,
                                 token_hash: str, expires_at: datetime) -> dict:
        """Create the user AND their first session atomically. Raise EmailTaken if the email exists."""

    def get_user_by_email(self, email: str) -> dict | None: ...

    def create_session(self, *, token_hash: str, user_id: int, expires_at: datetime) -> None: ...

    def get_session(self, token_hash: str) -> dict | None:
        """Return {"expires_at": datetime, "user": {...}} or None."""

    def delete_session(self, token_hash: str) -> None: ...

    def update_password_hash(self, user_id: int, password_hash: str) -> None: ...


_DUMMY_HASHES: dict[int, str] = {}


def _dummy_hash(hasher: PasswordHasher) -> str:
    """A throwaway hash, computed once per hasher, used when the email does not exist."""
    key = id(hasher)
    if key not in _DUMMY_HASHES:
        _DUMMY_HASHES[key] = hash_password("not-a-real-password", hasher)
    return _DUMMY_HASHES[key]


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)  # naive UTC, matching MySQL DATETIME columns


def public_user(row: dict) -> dict:
    """Pick the safe fields. This is the ONLY place user rows become API data (no hash, no contact info)."""
    return {"id": row["id"], "email": row["email"], "display_name": row["display_name"], "role": row["role"]}


class AuthService:
    def __init__(self, store: AuthStore, *, lifetime: timedelta = timedelta(hours=168),
                 hasher: PasswordHasher = default_hasher, clock: Callable[[], datetime] = utc_now):
        self.store, self.lifetime, self.hasher, self.clock = store, lifetime, hasher, clock

    def register(self, *, display_name: str, email: str, password: str) -> tuple[dict, str]:
        """Returns (public user, session token). Input is already validated by the schema."""
        token = new_session_token()
        row = self.store.create_user_with_session(
            email=email, password_hash=hash_password(password, self.hasher), display_name=display_name,
            token_hash=hash_token(token), expires_at=self.clock() + self.lifetime,
        )
        return public_user(row), token

    def login(self, *, email: str, password: str) -> tuple[dict, str]:
        row = self.store.get_user_by_email(email)
        if row is None:
            verify_password(_dummy_hash(self.hasher), password, self.hasher)  # same work as a real login: blunts timing guesses
            raise InvalidCredentials()
        if not verify_password(row["password_hash"], password, self.hasher) or not row.get("is_active", True):
            raise InvalidCredentials()
        if needs_rehash(row["password_hash"], self.hasher):
            self.store.update_password_hash(row["id"], hash_password(password, self.hasher))
        token = new_session_token()
        self.store.create_session(token_hash=hash_token(token), user_id=row["id"], expires_at=self.clock() + self.lifetime)
        return public_user(row), token

    def user_for_token(self, token: str | None) -> dict:
        """The identity comes ONLY from the verified session token, never from anything the client claims."""
        if not token:
            raise NotAuthenticated()
        token_hash = hash_token(token)
        session = self.store.get_session(token_hash)
        if session is None:
            raise NotAuthenticated()
        if session["expires_at"] <= self.clock():
            self.store.delete_session(token_hash)  # tidy up the expired session
            raise NotAuthenticated()
        user = session["user"]
        if not user.get("is_active", True):
            raise NotAuthenticated()
        return public_user(user)

    def logout(self, token: str | None) -> None:
        """Ends the session on the server, so the old cookie is useless even if someone kept a copy."""
        if token:
            self.store.delete_session(hash_token(token))
