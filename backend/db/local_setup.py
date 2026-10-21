"""One-time local MySQL setup. Run it YOURSELF in your own terminal (from the backend folder):

    python -m db.local_setup                      create the database and two limited accounts
    python -m db.local_setup --rotate-passwords   ALSO give the two EXISTING campusconnect accounts new passwords

How it keeps secrets safe
  * It asks for the MySQL administrator login at a hidden prompt. That password is used for this run only:
    never printed, never saved, never written to a file, never passed on a command line.
  * It generates random passwords for the two application accounts in memory and writes them ONLY to
    backend/.env (git-ignored). No SQL file containing passwords is created.
  * It only ever touches the database `campusconnect` and the accounts `campusconnect_app` and
    `campusconnect_migrator`. It does not read, change or delete anything else.
  * It shows what it will do and asks you to type YES before changing anything.
"""
import getpass
import os
import re
import secrets
import sys
from pathlib import Path

import mysql.connector

from core.config import BACKEND_DIR, load_environment

DB_NAME = "campusconnect"
APP_USER, MIGRATE_USER = "campusconnect_app", "campusconnect_migrator"
HOSTS = ("localhost", "127.0.0.1")  # MySQL treats these as two different places an account can connect from
APP_PRIVS = "SELECT, INSERT, UPDATE, DELETE"
MIGRATE_PRIVS = "CREATE, ALTER, INDEX, REFERENCES, SELECT, INSERT, UPDATE, DELETE"
ACCOUNTS = {APP_USER: APP_PRIVS, MIGRATE_USER: MIGRATE_PRIVS}
ENV_PATH = BACKEND_DIR / ".env"
ENV_EXAMPLE = BACKEND_DIR / ".env.example"


# ---- pure helpers (unit-tested without MySQL) ----------------------------------------------------------------

def plan(existing: set[tuple[str, str]], database_exists: bool, rotate: bool) -> dict:
    """Decide what to do. `existing` = {(user, host)} of OUR accounts that already exist in MySQL."""
    wanted = {(u, h) for u in ACCOUNTS for h in HOSTS}
    present = wanted & existing
    if present and not rotate:
        return {"action": "stop_existing", "present": sorted(present)}
    return {
        "action": "apply",
        "create_database": not database_exists,
        "create": sorted(wanted - existing),
        "alter": sorted(present),  # only reached with --rotate-passwords
    }


def update_env_text(text: str, updates: dict[str, str]) -> str:
    """Replace KEY=value lines (or append them). Other lines are left exactly as they are."""
    lines, seen = text.splitlines(), set()
    for i, line in enumerate(lines):
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=", line)
        if m and m.group(1) in updates:
            lines[i] = f"{m.group(1)}={updates[m.group(1)]}"
            seen.add(m.group(1))
    lines += [f"{k}={v}" for k, v in updates.items() if k not in seen]
    return "\n".join(lines) + "\n"


def write_env(updates: dict[str, str], path: Path = ENV_PATH, template: Path = ENV_EXAMPLE) -> None:
    if path.exists():
        text = path.read_text(encoding="utf-8")
    else:
        text = template.read_text(encoding="utf-8") if template.exists() else ""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(update_env_text(text, updates), encoding="utf-8")
    os.replace(tmp, path)  # atomic: never leaves a half-written .env


# ---- the interactive part -------------------------------------------------------------------------------------

def _err(exc: mysql.connector.Error) -> str:
    return f"MySQL error {getattr(exc, 'errno', '?')}: {getattr(exc, 'msg', 'see MySQL log')}"


def main(argv: list[str]) -> int:
    rotate = "--rotate-passwords" in argv
    load_environment()
    host = os.environ.get("DB_HOST", "127.0.0.1")
    try:
        port = int(os.environ.get("DB_PORT", "3306"))
    except ValueError:
        print("DB_PORT in backend/.env is not a number.")
        return 2
    if host not in ("127.0.0.1", "localhost", "::1"):
        print("Refusing to run: DB_HOST is not a local address. This setup is for your own machine only.")
        return 2

    print("CampusConnect one-time MySQL setup")
    print(f"Connecting to MySQL on {host}:{port}. Enter the MySQL ADMINISTRATOR login (not the app login).")
    admin_user = input("Admin user [root]: ").strip() or "root"
    admin_pw = getpass.getpass("Admin password (hidden, not saved): ")
    try:
        conn = mysql.connector.connect(host=host, port=port, user=admin_user, password=admin_pw, connection_timeout=5)
    except mysql.connector.Error as exc:
        if getattr(exc, "errno", None) == 1045:
            print("MySQL rejected that administrator login (error 1045). Nothing was changed.")
        else:
            print(f"Could not connect. {_err(exc)}. Nothing was changed.")
        return 1
    finally:
        admin_pw = None

    try:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name = %s", (DB_NAME,))
        database_exists = cur.fetchone()[0] > 0
        cur.execute("SELECT user, host FROM mysql.user WHERE user IN (%s, %s)", (APP_USER, MIGRATE_USER))
        existing = {(u, h) for u, h in cur.fetchall()}
        decision = plan(existing, database_exists, rotate)

        print(f"\nDatabase `{DB_NAME}` exists: {database_exists}")
        print("Existing campusconnect accounts: " + (", ".join(f"{u}@{h}" for u, h in sorted(existing)) or "none"))
        if decision["action"] == "stop_existing":
            print("\nSTOPPING. These dedicated accounts already exist, and I cannot know their passwords:")
            for u, h in decision["present"]:
                print(f"  {u}@{h}")
            print("Nothing was changed. If you want new random passwords for ONLY these two accounts, run again with --rotate-passwords.")
            return 1

        print("\nPlanned changes (only the database and accounts named here are touched):")
        if decision["create_database"]:
            print(f"  create database `{DB_NAME}`")
        for u, h in decision["create"]:
            print(f"  create account {u}@{h}  (privileges on {DB_NAME}.* only: {ACCOUNTS[u]})")
        for u, h in decision["alter"]:
            print(f"  set a NEW random password for existing account {u}@{h} and (re)grant its {DB_NAME}.* privileges")
        print(f"  write the new passwords into {ENV_PATH} (git-ignored)")
        if input("\nType YES to continue: ").strip() != "YES":
            print("Cancelled. Nothing was changed.")
            return 1

        passwords = {u: secrets.token_urlsafe(24) for u in ACCOUNTS}
        if decision["create_database"]:
            cur.execute(f"CREATE DATABASE `{DB_NAME}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
        for u, h in decision["create"]:
            cur.execute("CREATE USER %s@%s IDENTIFIED BY %s", (u, h, passwords[u]))
        for u, h in decision["alter"]:
            cur.execute("ALTER USER %s@%s IDENTIFIED BY %s", (u, h, passwords[u]))
        for u, privs in ACCOUNTS.items():
            for h in HOSTS:
                cur.execute(f"GRANT {privs} ON `{DB_NAME}`.* TO %s@%s", (u, h))
        cur.execute("FLUSH PRIVILEGES")
    except mysql.connector.Error as exc:
        print(f"\nFAILED part-way. {_err(exc)}")
        print("Some changes may have been applied. Re-run to see the current state; nothing outside campusconnect was touched.")
        return 1
    finally:
        conn.close()

    write_env({
        "DB_NAME": DB_NAME, "DB_USER": APP_USER, "DB_PASSWORD": passwords[APP_USER],
        "MIGRATE_DB_USER": MIGRATE_USER, "MIGRATE_DB_PASSWORD": passwords[MIGRATE_USER],
    })
    print("\nDone. New passwords were written to backend/.env (not shown).")

    # Verify: one login attempt per application account, using the new passwords.
    ok = True
    for u in ACCOUNTS:
        try:
            c = mysql.connector.connect(host=host, port=port, user=u, password=passwords[u], database=DB_NAME, connection_timeout=5)
            cur = c.cursor()
            cur.execute("SHOW GRANTS")
            grants = [r[0] for r in cur.fetchall()]
            c.close()
            print(f"login check OK: {u}")
            for g in grants:
                print("   ", g)
        except mysql.connector.Error as exc:
            ok = False
            print(f"login check FAILED: {u} ({_err(exc)})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
