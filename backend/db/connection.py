"""MySQL access: a small connection pool plus safe helpers.

A *pool* keeps a few connections open and lends them out, which is much cheaper than opening a new
connection for every request. Always borrow a connection with `connection()` or `transaction()` so it
is returned to the pool even when something fails.
"""
import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager

import mysql.connector
from mysql.connector import errorcode, pooling

from core.config import DatabaseSettings
from core.errors import AppError

log = logging.getLogger("campusconnect.db")


class DatabaseUnavailable(AppError):
    def __init__(self, message: str = "The database is currently unavailable."):
        super().__init__(503, "database_unavailable", message)


class Database:
    def __init__(self, settings: DatabaseSettings | None, config_error: str | None = None):
        self._settings = settings
        self._config_error = config_error
        self._pool: pooling.MySQLConnectionPool | None = None
        self._lock = threading.Lock()

    @property
    def configured(self) -> bool:
        return self._settings is not None

    def _get_pool(self) -> pooling.MySQLConnectionPool:
        if self._settings is None:
            raise DatabaseUnavailable("The database is not configured. Check backend/.env.")
        with self._lock:
            if self._pool is None:  # created on first use; a failure is not cached, so the next call retries
                s = self._settings
                try:
                    self._pool = pooling.MySQLConnectionPool(
                        pool_name="campusconnect", pool_size=s.pool_size, pool_reset_session=True,
                        host=s.host, port=s.port, database=s.name, user=s.user, password=s.password,
                        connection_timeout=s.connect_timeout, charset="utf8mb4",
                    )
                except mysql.connector.Error as exc:
                    # Log only the numeric MySQL error code: messages can include user and host names.
                    log.error("Could not open database pool (MySQL error %s)", getattr(exc, "errno", "?"))
                    raise DatabaseUnavailable() from None
            return self._pool

    @contextmanager
    def connection(self) -> Iterator[mysql.connector.MySQLConnection]:
        """Borrow a connection. It goes back to the pool automatically."""
        try:
            conn = self._get_pool().get_connection()
        except mysql.connector.Error as exc:
            log.error("Could not borrow a database connection (MySQL error %s)", getattr(exc, "errno", "?"))
            raise DatabaseUnavailable() from None
        try:
            yield conn
        finally:
            conn.close()  # for a pooled connection this returns it to the pool

    @contextmanager
    def transaction(self) -> Iterator[mysql.connector.MySQLConnection]:
        """Several writes that must all succeed or all fail. Commits at the end, rolls back on any error.

        Usage:
            with db.transaction() as conn:
                cur = conn.cursor()
                cur.execute("INSERT ... VALUES (%s, %s)", (a, b))   # always pass values as parameters
        """
        with self.connection() as conn:
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def ping(self) -> None:
        """Raise DatabaseUnavailable unless a trivial query works."""
        try:
            with self.connection() as conn:
                cur = conn.cursor()
                cur.execute("SELECT 1")
                cur.fetchall()
                cur.close()
        except mysql.connector.Error as exc:
            log.error("Database ping failed (MySQL error %s)", getattr(exc, "errno", "?"))
            raise DatabaseUnavailable() from None


@contextmanager
def db_errors():
    """Wrap database work: turn unexpected MySQL errors into safe 503 responses (only the error number is logged)."""
    try:
        yield
    except AppError:
        raise
    except mysql.connector.Error as exc:
        errno = getattr(exc, "errno", None)
        log.error("Database error (MySQL error %s)", errno)
        if errno == errorcode.ER_NO_SUCH_TABLE:
            raise AppError(503, "database_not_ready", "The database has not been set up yet.") from None
        raise DatabaseUnavailable() from None
