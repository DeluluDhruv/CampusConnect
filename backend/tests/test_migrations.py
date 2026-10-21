import re

from db.migrate import MIGRATIONS_DIR, checksum, migration_files, split_statements


def test_split_ignores_comments_and_blank_parts():
    sql = "-- a note\nCREATE TABLE a (id INT);\n\n-- another\nCREATE TABLE b (id INT);"
    assert split_statements(sql) == ["CREATE TABLE a (id INT)", "CREATE TABLE b (id INT)"]


def test_initial_schema_has_the_expected_tables():
    sql = (MIGRATIONS_DIR / "001_initial_schema.sql").read_text(encoding="utf-8")
    stmts = split_statements(sql)
    names = [s.split()[2] for s in stmts]
    assert names == ["users", "reports", "claims", "help_requests", "help_responses"]
    assert all(s.startswith("CREATE TABLE ") and "IF NOT EXISTS" not in s for s in stmts)  # never overwrite silently


def test_every_foreign_key_restricts_deletes():
    sql = "\n".join(split_statements((MIGRATIONS_DIR / "001_initial_schema.sql").read_text(encoding="utf-8")))  # comments removed
    assert sql.count("FOREIGN KEY") == sql.count("ON DELETE RESTRICT") == 7


def test_sessions_migration_is_one_table_that_stores_only_token_hashes():
    stmts = split_statements((MIGRATIONS_DIR / "002_sessions.sql").read_text(encoding="utf-8"))
    assert len(stmts) == 1 and stmts[0].startswith("CREATE TABLE sessions ")
    assert "token_hash" in stmts[0] and "UNIQUE KEY uq_sessions_token" in stmts[0]
    assert not re.search(r"^\s*token\s", stmts[0], re.MULTILINE)  # there is no column holding a raw token


def test_verification_question_migration_adds_one_nullable_public_column_and_changes_nothing_else():
    stmts = split_statements((MIGRATIONS_DIR / "003_report_verification_question.sql").read_text(encoding="utf-8"))
    assert len(stmts) == 1
    sql = " ".join(stmts[0].split())
    assert sql == "ALTER TABLE reports ADD COLUMN verification_question VARCHAR(200) NULL AFTER private_verification_detail"
    assert "DROP" not in sql and "NOT NULL" not in sql.replace("NULL AFTER", "")          # additive and nullable: existing rows stay valid


def test_migrations_sorted_and_checksum_stable():
    files = migration_files()
    assert [f.name for f in files] == ["001_initial_schema.sql", "002_sessions.sql", "003_report_verification_question.sql"]
    assert checksum("a") == checksum("a") != checksum("b")
