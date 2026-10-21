"""Settings read from environment variables (and from backend/.env during development).

Rule: error messages may name a missing *variable*, but never print a *value*.
"""
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

APP_VERSION = "0.1.0"
BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"


class ConfigError(Exception):
    """Configuration is missing or invalid. The message is safe to show (no secret values)."""


def load_environment() -> None:
    """Load backend/.env into the process environment. Real environment variables win."""
    load_dotenv(BACKEND_DIR / ".env", override=False)


@dataclass(frozen=True)
class DatabaseSettings:
    host: str
    port: int
    name: str
    user: str
    password: str = ""
    pool_size: int = 5
    connect_timeout: int = 5

    def __repr__(self) -> str:  # never leak the password in logs or tracebacks
        return (f"DatabaseSettings(host={self.host!r}, port={self.port}, name={self.name!r}, "
                f"user={self.user!r}, password='***')")


@dataclass(frozen=True)
class Settings:
    app_env: str
    cors_origins: tuple[str, ...]
    db: DatabaseSettings | None  # None when database settings are missing or invalid
    db_error: str | None         # safe explanation shown by /api/health/db
    session_lifetime_hours: int = 168  # a login lasts 7 days, then the user must log in again
    cookie_secure: bool = False        # True in production: the cookie is only sent over HTTPS
    upload_dir: Path = BACKEND_DIR / "uploads"  # where processed photos are stored


def _int(env: Mapping[str, str], key: str, default: int, minimum: int, maximum: int) -> int:
    raw = env.get(key, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{key} must be a whole number.") from None
    if not minimum <= value <= maximum:
        raise ConfigError(f"{key} must be between {minimum} and {maximum}.")
    return value


def load_database_settings(
    env: Mapping[str, str], user_key: str = "DB_USER", password_key: str = "DB_PASSWORD"
) -> DatabaseSettings:
    """Build database settings or raise ConfigError naming what is missing (never values)."""
    required = ["DB_HOST", "DB_NAME", user_key, password_key]
    missing = [k for k in required if not env.get(k, "").strip()]
    if missing:
        raise ConfigError("Missing database settings: " + ", ".join(missing) + ". Copy backend/.env.example to backend/.env and fill it in.")
    return DatabaseSettings(
        host=env["DB_HOST"].strip(),
        port=_int(env, "DB_PORT", 3306, 1, 65535),
        name=env["DB_NAME"].strip(),
        user=env[user_key].strip(),
        password=env[password_key],
        pool_size=_int(env, "DB_POOL_SIZE", 5, 1, 32),
        connect_timeout=_int(env, "DB_CONNECT_TIMEOUT", 5, 1, 60),
    )


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env
    origins = tuple(o.strip() for o in env.get("CORS_ORIGINS", DEFAULT_CORS_ORIGINS).split(",") if o.strip())
    try:
        db, db_error = load_database_settings(env), None
    except ConfigError as exc:
        db, db_error = None, str(exc)
    app_env = env.get("APP_ENV", "development")
    secure_raw = env.get("COOKIE_SECURE", "").strip().lower()
    cookie_secure = secure_raw in ("1", "true", "yes") if secure_raw else app_env == "production"
    try:
        lifetime = _int(env, "SESSION_LIFETIME_HOURS", 168, 1, 24 * 90)
    except ConfigError:
        lifetime = 168  # invalid value: fall back to the safe default
    upload_dir = Path(env.get("UPLOAD_DIR", "uploads").strip() or "uploads")
    if not upload_dir.is_absolute():
        upload_dir = BACKEND_DIR / upload_dir
    return Settings(app_env=app_env, cors_origins=origins, db=db, db_error=db_error,
                    session_lifetime_hours=lifetime, cookie_secure=cookie_secure, upload_dir=upload_dir)
