"""Unit tests of the authentication rules using an in-memory test double (see fakes.py). No MySQL involved."""
import pytest

from core.security import hash_password, hash_token, verify_password
from fakes import FAST_HASHER, make_service
from services.auth_service import EmailTaken, InvalidCredentials, NotAuthenticated, public_user

PW = "a-good-password"


def register(service, email="a@example.test", name="Asha"):
    return service.register(display_name=name, email=email, password=PW)


def test_register_returns_safe_user_and_a_token():
    service, store, _ = make_service()
    user, token = register(service)
    assert user == {"id": 1, "email": "a@example.test", "display_name": "Asha", "role": "student"}
    assert token and "password" not in str(user)


def test_password_is_stored_only_as_a_hash():
    service, store, _ = make_service()
    register(service)
    stored = store.users[1]["password_hash"]
    assert stored != PW and PW not in stored and verify_password(stored, PW, FAST_HASHER)


def test_session_token_is_stored_only_as_a_hash():
    service, store, _ = make_service()
    _, token = register(service)
    assert token not in store.sessions and hash_token(token) in store.sessions


def test_duplicate_email_is_rejected():
    service, store, _ = make_service()
    register(service)
    with pytest.raises(EmailTaken) as err:
        register(service, name="Someone else")
    assert err.value.status_code == 409 and len(store.users) == 1


def test_login_success_creates_a_new_session():
    service, store, _ = make_service()
    register(service)
    user, token = service.login(email="a@example.test", password=PW)
    assert user["email"] == "a@example.test" and service.user_for_token(token)["id"] == 1
    assert len(store.sessions) == 2  # one from registering, one from logging in


def test_wrong_password_and_unknown_email_look_identical():
    service, _, _ = make_service()
    register(service)
    with pytest.raises(InvalidCredentials) as wrong_pw:
        service.login(email="a@example.test", password="wrong-password")
    with pytest.raises(InvalidCredentials) as no_user:
        service.login(email="nobody@example.test", password=PW)
    assert (wrong_pw.value.status_code, wrong_pw.value.code, wrong_pw.value.message) == \
           (no_user.value.status_code, no_user.value.code, no_user.value.message) == (401, "invalid_credentials", "Incorrect email or password.")


def test_disabled_account_cannot_log_in():
    service, store, _ = make_service()
    register(service)
    store.users[1]["is_active"] = 0
    with pytest.raises(InvalidCredentials):
        service.login(email="a@example.test", password=PW)


def test_token_identifies_the_user_and_nothing_else_does():
    service, _, _ = make_service()
    _, token = register(service)
    assert service.user_for_token(token)["email"] == "a@example.test"
    for bad in (None, "", "forged-token", token + "x"):
        with pytest.raises(NotAuthenticated):
            service.user_for_token(bad)


def test_session_expires_and_is_removed():
    service, store, clock = make_service(hours=2)
    _, token = register(service)
    clock.advance(hours=1, minutes=59)
    assert service.user_for_token(token)
    clock.advance(minutes=2)
    with pytest.raises(NotAuthenticated):
        service.user_for_token(token)
    assert store.sessions == {}  # the expired session was cleaned up


def test_logout_kills_the_session_on_the_server():
    service, store, _ = make_service()
    _, token = register(service)
    service.logout(token)
    with pytest.raises(NotAuthenticated):
        service.user_for_token(token)  # a copied cookie no longer works


def test_logout_without_a_session_is_harmless():
    service, _, _ = make_service()
    service.logout(None)
    service.logout("never-existed")


def test_disabled_account_loses_access_with_an_existing_session():
    service, store, _ = make_service()
    _, token = register(service)
    store.users[1]["is_active"] = 0
    with pytest.raises(NotAuthenticated):
        service.user_for_token(token)


def test_login_upgrades_a_weak_old_hash():
    service, store, _ = make_service()
    register(service)
    from core.security import default_hasher
    from services.auth_service import AuthService  # noqa: E402
    strong_service = AuthService(store, hasher=default_hasher, clock=service.clock)
    strong_service.login(email="a@example.test", password=PW)
    upgraded = store.users[1]["password_hash"]
    assert "m=65536,t=3,p=4" in upgraded  # the stronger default settings, not the weak test ones
    assert verify_password(upgraded, PW, default_hasher)


def test_public_user_never_leaks_secrets():
    row = {"id": 5, "email": "e@x.test", "display_name": "E", "role": "admin", "password_hash": "HASH", "contact_info": "private", "is_active": 1}
    assert set(public_user(row)) == {"id", "email", "display_name", "role"}
