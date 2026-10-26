import pytest

from core.config import ConfigError, load_database_settings, load_settings

GOOD = {"DB_HOST": "127.0.0.1", "DB_NAME": "campusconnect", "DB_USER": "u", "DB_PASSWORD": "s3cret-value"}


def test_complete_settings_load():
    s = load_settings(GOOD)
    assert s.db is not None and s.db_error is None
    assert (s.db.host, s.db.port, s.db.name, s.db.pool_size) == ("127.0.0.1", 3306, "campusconnect", 5)


def test_missing_settings_name_variables_but_no_values():
    s = load_settings({"DB_HOST": "127.0.0.1", "DB_PASSWORD": "s3cret-value"})
    assert s.db is None
    assert "DB_NAME" in s.db_error and "DB_USER" in s.db_error
    assert "s3cret-value" not in s.db_error and "127.0.0.1" not in s.db_error


def test_empty_environment_is_reported_not_crashed():
    s = load_settings({})
    assert s.db is None and "DB_HOST" in s.db_error


def test_blank_values_count_as_missing():
    assert load_settings({**GOOD, "DB_USER": "   "}).db is None


@pytest.mark.parametrize(
    "key,value", [("DB_PORT", "abc"), ("DB_PORT", "70000"), ("DB_POOL_SIZE", "0"), ("DB_CONNECT_TIMEOUT", "-1")]
)
def test_invalid_numbers_are_rejected(key, value):
    with pytest.raises(ConfigError) as err:
        load_database_settings({**GOOD, key: value})
    assert key in str(err.value) and value not in str(err.value)


def test_invalid_number_does_not_crash_app_settings():
    s = load_settings({**GOOD, "DB_PORT": "abc"})
    assert s.db is None and "DB_PORT" in s.db_error


def test_password_hidden_in_repr():
    assert "s3cret-value" not in repr(load_settings(GOOD).db)


def test_cors_defaults_to_vite_dev_server():
    assert "http://localhost:5173" in load_settings(GOOD).cors_origins


def test_cors_origins_parsed_from_env():
    s = load_settings({**GOOD, "CORS_ORIGINS": " https://a.example , https://b.example "})
    assert s.cors_origins == ("https://a.example", "https://b.example")


def test_migration_user_uses_its_own_variables():
    env = {**GOOD, "MIGRATE_DB_USER": "m", "MIGRATE_DB_PASSWORD": "other"}
    s = load_database_settings(env, "MIGRATE_DB_USER", "MIGRATE_DB_PASSWORD")
    assert s.user == "m" and s.password == "other"
    with pytest.raises(ConfigError, match="MIGRATE_DB_USER"):
        load_database_settings(GOOD, "MIGRATE_DB_USER", "MIGRATE_DB_PASSWORD")
