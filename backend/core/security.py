"""Password hashing and session tokens. We use well-known libraries and never invent our own crypto.

* Passwords: Argon2id via argon2-cffi (a modern, memory-hard password hash). Only the hash is stored.
* Session tokens: long random strings. The browser gets the token; the database stores only its SHA-256
  hash, so someone who reads the database cannot log in as a user.
"""
import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

SESSION_COOKIE = "cc_session"

default_hasher = PasswordHasher()  # argon2id with the library's recommended defaults


def hash_password(password: str, hasher: PasswordHasher = default_hasher) -> str:
    return hasher.hash(password)


def verify_password(stored_hash: str, password: str, hasher: PasswordHasher = default_hasher) -> bool:
    """True only if the password matches. Never raises for a wrong password or a malformed hash."""
    try:
        return hasher.verify(stored_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(stored_hash: str, hasher: PasswordHasher = default_hasher) -> bool:
    """True if the hash was made with weaker settings than the current ones (re-hash at next login)."""
    try:
        return hasher.check_needs_rehash(stored_hash)
    except InvalidHashError:
        return False


def new_session_token() -> str:
    return secrets.token_urlsafe(32)  # 256 bits of randomness


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
