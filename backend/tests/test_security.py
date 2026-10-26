from core.security import (
    default_hasher,
    hash_password,
    hash_token,
    needs_rehash,
    new_session_token,
    verify_password,
)
from fakes import FAST_HASHER


def test_hash_is_argon2id_and_not_the_password():
    h = hash_password("correct horse battery", default_hasher)
    assert h.startswith("$argon2id$") and "correct horse" not in h


def test_correct_password_verifies_and_wrong_does_not():
    h = hash_password("s3cret-pass", FAST_HASHER)
    assert verify_password(h, "s3cret-pass", FAST_HASHER) is True
    assert verify_password(h, "s3cret-pasS", FAST_HASHER) is False
    assert verify_password(h, "", FAST_HASHER) is False


def test_same_password_gets_different_hashes_because_of_salt():
    assert hash_password("same", FAST_HASHER) != hash_password("same", FAST_HASHER)


def test_garbage_hash_is_rejected_without_crashing():
    assert verify_password("not-a-hash", "x", FAST_HASHER) is False
    assert verify_password("", "x", FAST_HASHER) is False
    assert needs_rehash("not-a-hash", FAST_HASHER) is False


def test_unicode_and_long_passwords_work():
    pw = "pässwörd-密码-" + "x" * 100
    assert verify_password(hash_password(pw, FAST_HASHER), pw, FAST_HASHER)


def test_weaker_hash_is_flagged_for_rehash():
    weak = hash_password("x", FAST_HASHER)
    assert needs_rehash(weak, default_hasher) is True
    assert needs_rehash(hash_password("x", default_hasher), default_hasher) is False


def test_session_tokens_are_unique_and_long():
    tokens = {new_session_token() for _ in range(200)}
    assert len(tokens) == 200 and all(len(t) >= 40 for t in tokens)


def test_token_hash_is_stable_hex_and_differs_from_token():
    t = new_session_token()
    assert hash_token(t) == hash_token(t) != t
    assert len(hash_token(t)) == 64 and int(hash_token(t), 16) >= 0
