"""Apply the versioned SQL files in db/migrations/ to the database (decision D7: plain SQL, no Alembic).

Run from the backend folder:
    python -m db.migrate            apply any new migrations
    python -m db.migrate --status   show what is applied / pending (changes nothing)

Uses the MIGRATE_DB_USER account from backend/.env, which may change table structure.
The normal app account cannot, by design.

Safety: files are applied in name order, each only once. Applied files are recorded with a checksum, and the
runner refuses to continue if an already-applied file was edited. Tables are created with plain CREATE TABLE
(not IF NOT EXISTS) so existing data is never overwritten. MySQL cannot roll back structure changes, so if a
migration fails half-way, fix it by hand and re-run: see docs/DATABASE_SCHEMA.md.
"""
import hashlib
import os
import re
import sys
from pathlib import Path

import mysql.connector

from core.config import ConfigError, load_database_settings, load_environment

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
TRACKING_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
  version    VARCHAR(100) NOT NULL PRIMARY KEY,
  checksum   CHAR(64)     NOT NULL,
  applied_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""


def split_statements(sql: str) -> list[str]:
    """Drop `--` comments and split on semicolons. Migration files must not contain ';' in strings or comments."""
    without_comments = re.sub(r"--[^\n]*", "", sql)
    return [s.strip() for s in without_comments.split(";") if s.strip()]


def checksum(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def migration_files() -> list[Path]:
    return sorted(MIGRATIONS_DIR.glob("*.sql"))


def run(status_only: bool = False) -> int:
    load_environment()
    try:
        s = load_database_settings(os.environ, "MIGRATE_DB_USER", "MIGRATE_DB_PASSWORD")
    except ConfigError as exc:
        print(f"Configuration problem: {exc}")
        return 2
    try:
        conn = mysql.connector.connect(host=s.host, port=s.port, database=s.name, user=s.user,
                                       password=s.password, connection_timeout=s.connect_timeout, charset="utf8mb4")
    except mysql.connector.Error as exc:
        print(f"Could not connect to the database (MySQL error {getattr(exc, 'errno', '?')}). Is MySQL running and is backend/.env correct?")
        return 1
    try:
        cur = conn.cursor()
        cur.execute(TRACKING_TABLE)
        cur.execute("SELECT version, checksum FROM schema_migrations")
        applied = dict(cur.fetchall())
        pending = []
        for f in migration_files():
            text = f.read_text(encoding="utf-8")
            if f.name in applied:
                if applied[f.name] != checksum(text):
                    print(f"STOP: {f.name} was already applied but has been edited since. Add a new migration instead.")
                    return 3
                print(f"applied  {f.name}")
            else:
                print(f"pending  {f.name}")
                pending.append((f, text))
        if status_only or not pending:
            print("Nothing to apply." if not pending else f"{len(pending)} pending (not applied: --status).")
            return 0
        for f, text in pending:
            print(f"applying {f.name} ...")
            for stmt in split_statements(text):
                cur.execute(stmt)
            cur.execute("INSERT INTO schema_migrations (version, checksum) VALUES (%s, %s)", (f.name, checksum(text)))
            conn.commit()
            print(f"done     {f.name}")
        return 0
    except mysql.connector.Error as exc:
        print(f"Migration failed (MySQL error {getattr(exc, 'errno', '?')}): {exc.msg if hasattr(exc, 'msg') else 'see MySQL log'}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(run(status_only="--status" in sys.argv))
