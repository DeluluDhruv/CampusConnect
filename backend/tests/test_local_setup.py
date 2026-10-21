from db.local_setup import ACCOUNTS, HOSTS, plan, update_env_text, write_env

ALL = {(u, h) for u in ACCOUNTS for h in HOSTS}


def test_fresh_server_creates_database_and_all_accounts():
    d = plan(set(), database_exists=False, rotate=False)
    assert d["action"] == "apply" and d["create_database"] is True
    assert set(d["create"]) == ALL and d["alter"] == []


def test_existing_database_is_not_recreated():
    assert plan(set(), database_exists=True, rotate=False)["create_database"] is False


def test_existing_accounts_stop_the_run_unless_rotating():
    d = plan({("campusconnect_app", "localhost")}, database_exists=True, rotate=False)
    assert d["action"] == "stop_existing" and d["present"] == [("campusconnect_app", "localhost")]


def test_rotate_alters_existing_and_creates_missing_only():
    existing = {("campusconnect_app", "localhost")}
    d = plan(existing, database_exists=True, rotate=True)
    assert d["action"] == "apply" and d["alter"] == sorted(existing)
    assert set(d["create"]) == ALL - existing


def test_only_our_two_accounts_are_ever_planned():
    d = plan({("someone_else", "localhost")}, database_exists=False, rotate=False)
    assert d["action"] == "apply" and all(u in ACCOUNTS for u, _ in d["create"] + d["alter"])


def test_env_update_replaces_and_appends_but_keeps_other_lines():
    text = "APP_ENV=development\n# keep me\nDB_PASSWORD=old\n"
    out = update_env_text(text, {"DB_PASSWORD": "new", "DB_NAME": "campusconnect"})
    assert "DB_PASSWORD=new" in out and "DB_PASSWORD=old" not in out
    assert "APP_ENV=development" in out and "# keep me" in out and out.endswith("DB_NAME=campusconnect\n")


def test_write_env_is_atomic_and_creates_from_template(tmp_path):
    template = tmp_path / ".env.example"
    template.write_text("APP_ENV=development\nDB_PASSWORD=replace-me\n", encoding="utf-8")
    target = tmp_path / ".env"
    write_env({"DB_PASSWORD": "secret"}, path=target, template=template)
    assert target.read_text(encoding="utf-8") == "APP_ENV=development\nDB_PASSWORD=secret\n"
    assert not (tmp_path / ".env.tmp").exists()
