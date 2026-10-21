"""Possible-match suggestions (Phase 10). Auth and reports are in-memory TEST DOUBLES (fakes.py): these check ranking,
explanations, permissions, privacy, safe fallbacks and that suggesting never changes anything. They do NOT test MySQL.
The TF-IDF matcher itself is the real Phase 8 code (scikit-learn), run on tiny hand-written texts.
"""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from api.deps import get_auth_service, get_claim_service, get_matching_service, get_report_service
from conftest import CSRF_HEADERS, make_settings
from db.connection import DatabaseUnavailable
from fakes import FakeClaimStore, FakeReportStore, make_service
from main import create_app
from services.claim_service import ClaimService
from services.matching_service import MatchingService, MatchingUnavailable
from services.photo_service import PhotoStorage
from services.report_service import ReportService

TODAY = date.today().isoformat()
ACCOUNTS = {n: {"display_name": n.title(), "email": f"{n}@example.test", "password": "a-good-password"} for n in ("olivia", "asha", "ben")}


def report(kind, title, description, **extra):
    base = {"report_type": kind, "title": title, "category": "Electronics", "description": description, "location": "Library", "event_date": TODAY}
    if kind == "found":
        base["private_verification_detail"] = "secret scratch under the hinge"
        base["verification_question"] = "Where is the secret mark?"
    return {**base, **extra}


class Names:
    def __init__(self, users):
        self.users = users

    def __getitem__(self, i):
        return self.users[i]["display_name"]


@pytest.fixture
def world(tmp_path):
    auth, auth_store, _ = make_service()
    store = FakeReportStore()
    app = create_app(make_settings())
    app.dependency_overrides[get_auth_service] = lambda: auth
    app.dependency_overrides[get_report_service] = lambda: ReportService(store, PhotoStorage(tmp_path))
    app.dependency_overrides[get_claim_service] = lambda: ClaimService(FakeClaimStore(store, Names(auth_store.users)), store)
    app.dependency_overrides[get_matching_service] = lambda: MatchingService(store)

    def browser(name=None):
        c = TestClient(app, headers=CSRF_HEADERS)
        if name:
            assert c.post("/api/auth/register", json=ACCOUNTS[name]).status_code == 201
        return c
    return browser, store, app


def make(client, body):
    r = client.post("/api/reports", json=body)
    assert r.status_code == 201, r.text
    return r.json()["data"]["report"]["id"]


def suggest(client, rid, **params):
    return client.get(f"/api/reports/{rid}/suggestions", params=params)


def seeded(browser):
    owner, finder = browser("olivia"), browser("asha")
    lost = make(owner, report("lost", "Blue scientific calculator", "Blue Casio scientific calculator with a cracked corner"))
    best = make(finder, report("found", "Blue calculator", "Blue scientific calculator, corner cracked"))
    weak = make(finder, report("found", "Black umbrella", "Large black umbrella with a wooden handle, a calculator shaped keyring"))
    make(finder, report("found", "Green water bottle", "Green steel bottle"))
    return owner, finder, lost, best, weak


# ---------------- ranking and explanation ----------------
def test_ranks_the_closest_wording_first_and_explains_it(world):
    browser, _, _ = world
    owner, _, lost, best, weak = seeded(browser)
    data = suggest(owner, lost).json()["data"]
    ids = [s["id"] for s in data["suggestions"]]
    assert ids[0] == best and weak in ids and ids.index(best) < ids.index(weak)
    top = data["suggestions"][0]
    assert 0 < top["similarity"] <= 1
    assert {"calculator"} <= {t["term"] for t in top["shared_terms"]}
    assert all(t["contribution"] > 0 for t in top["shared_terms"])
    scores = [s["similarity"] for s in data["suggestions"]]
    assert scores == sorted(scores, reverse=True)


def test_response_is_honest_about_what_a_score_means(world):
    browser, _, _ = world
    owner, _, lost, *_ = seeded(browser)
    data = suggest(owner, lost).json()["data"]
    assert "not a probability" in data["notice"] and "never approve" in data["notice"]
    assert data["method"]["name"] == "tfidf_cosine" and "any score threshold" in data["method"]["not_used"]
    assert data["report"]["id"] == lost and data["candidates_considered"] == 3


def test_only_the_opposite_type_is_suggested_and_never_my_own_reports(world):
    browser, _, _ = world
    owner, finder, lost, best, _ = seeded(browser)
    other_lost = make(finder, report("lost", "Blue calculator lost", "Blue scientific calculator"))
    mine_found = make(owner, report("found", "Blue calculator mine", "Blue scientific calculator"))
    ids = [s["id"] for s in suggest(owner, lost, limit=10).json()["data"]["suggestions"]]
    assert other_lost not in ids and mine_found not in ids and best in ids
    # and from the finder's side the opposite type is lost reports
    ids = [s["id"] for s in suggest(finder, best, limit=10).json()["data"]["suggestions"]]
    assert lost in ids and other_lost not in ids


def test_limit_and_default_count(world):
    browser, _, _ = world
    owner, finder, lost, *_ = seeded(browser)
    for i in range(5):
        make(finder, report("found", f"Calculator {i}", "scientific calculator blue"))
    assert len(suggest(owner, lost).json()["data"]["suggestions"]) == 3
    assert len(suggest(owner, lost, limit=1).json()["data"]["suggestions"]) == 1
    assert len(suggest(owner, lost, limit=10).json()["data"]["suggestions"]) <= 10
    for bad in (0, 11, -1, "x"):
        assert suggest(owner, lost, limit=bad).status_code == 422


def test_items_with_no_shared_word_are_not_suggested(world):
    browser, _, _ = world
    owner, finder, *_ = (browser("olivia"), browser("asha"))
    lost = make(owner, report("lost", "Blue calculator", "scientific calculator"))
    make(finder, report("found", "Green bottle", "steel flask"))
    data = suggest(owner, lost).json()["data"]
    assert data["suggestions"] == [] and data["candidates_considered"] == 1


def test_same_category_and_location_are_context_not_score(world):
    browser, _, _ = world
    owner, finder = browser("olivia"), browser("asha")
    lost = make(owner, report("lost", "Blue calculator", "scientific calculator", category="Electronics", location="Library"))
    a = make(finder, report("found", "Blue calculator", "scientific calculator", category="Keys", location="Canteen"))
    s = suggest(owner, lost).json()["data"]["suggestions"][0]
    assert s["id"] == a and s["same_category"] is False and s["same_location"] is False and s["similarity"] > 0.9


# ---------------- empty / incomplete input ----------------
def test_no_candidates_gives_an_empty_list_not_an_error(world):
    browser, _, _ = world
    owner = browser("olivia")
    lost = make(owner, report("lost", "Blue calculator", "scientific calculator"))
    r = suggest(owner, lost)
    assert r.status_code == 200 and r.json()["data"]["suggestions"] == [] and r.json()["data"]["candidates_considered"] == 0


def test_reports_with_missing_descriptions_still_work(world):
    """The API requires a description, but older/imported rows may lack one: matching must cope (title only)."""
    browser, store, _ = world
    owner, finder = browser("olivia"), browser("asha")
    lost = make(owner, report("lost", "Blue calculator", "placeholder text here"))
    f = make(finder, report("found", "Blue calculator", "placeholder text here"))
    u = make(finder, report("found", "Umbrella", "placeholder text here"))
    for rid in (lost, f, u):
        store.rows[rid]["description"] = None
    r = suggest(owner, lost)
    assert r.status_code == 200 and r.json()["data"]["suggestions"][0]["id"] == f


def test_a_title_made_only_of_stop_words_gives_empty_not_a_crash(world):
    browser, store, _ = world
    owner, finder = browser("olivia"), browser("asha")
    lost = make(owner, report("lost", "the and of", "placeholder text here"))
    make(finder, report("found", "Blue calculator", "scientific calculator here"))
    store.rows[lost]["description"] = None
    r = suggest(owner, lost)
    assert r.status_code == 200 and r.json()["data"]["suggestions"] == []


def test_candidate_pool_is_capped(world):
    browser, store, app = world
    owner, finder = browser("olivia"), browser("asha")
    lost = make(owner, report("lost", "Blue calculator", "scientific calculator"))
    for i in range(6):
        make(finder, report("found", f"Calculator {i}", "scientific calculator"))
    app.dependency_overrides[get_matching_service] = lambda: MatchingService(store, pool_limit=4)
    assert suggest(owner, lost).json()["data"]["candidates_considered"] == 4


# ---------------- permissions ----------------
def test_login_is_required(world):
    browser, _, _ = world
    owner, *_ = seeded(browser)
    assert browser().get("/api/reports/1/suggestions").status_code == 401


def test_only_the_report_owner_may_ask(world):
    browser, _, _ = world
    owner, finder, lost, best, _ = seeded(browser)
    ben = browser("ben")
    assert suggest(ben, lost).status_code == 403 and suggest(finder, lost).status_code == 403


def test_unknown_report_is_404_and_closed_reports_are_hidden_from_others(world):
    browser, store, _ = world
    owner, finder, lost, *_ = seeded(browser)
    assert suggest(owner, 99999).status_code == 404
    store.rows[lost]["status"] = "closed"
    assert suggest(finder, lost).status_code == 404            # same answer as a missing report: no existence leak
    assert suggest(owner, lost).status_code == 409             # the owner sees it exists but cannot match a closed report


def test_resolved_reports_cannot_be_matched(world):
    browser, store, _ = world
    owner, _, lost, *_ = seeded(browser)
    store.rows[lost]["status"] = "resolved"
    r = suggest(owner, lost)
    assert r.status_code == 409 and r.json()["error"]["code"] == "report_not_matchable"


def test_candidates_that_are_closed_or_resolved_are_not_suggested(world):
    browser, store, _ = world
    owner, _, lost, best, weak = seeded(browser)
    store.rows[best]["status"] = "resolved"
    store.rows[weak]["status"] = "closed"
    ids = [s["id"] for s in suggest(owner, lost, limit=10).json()["data"]["suggestions"]]
    assert best not in ids and weak not in ids


def test_claim_pending_candidates_are_still_suggested(world):
    browser, store, _ = world
    owner, _, lost, best, _ = seeded(browser)
    store.rows[best]["status"] = "claim_pending"
    assert best in [s["id"] for s in suggest(owner, lost).json()["data"]["suggestions"]]


# ---------------- privacy ----------------
def test_suggestions_never_contain_private_or_contact_fields(world):
    browser, _, _ = world
    owner, *_ = seeded(browser)
    body = suggest(owner, 1).text
    for secret in ("secret scratch", "private_verification_detail", "verification_question", "Where is the secret mark", "contact", "user_id", "email"):
        assert secret not in body


def test_candidate_query_selects_no_private_columns(world):
    _, store, _ = world
    owner_rows = store.list_candidates(report_type="found", exclude_user_id=0, limit=10)
    assert all("private_verification_detail" not in r and "verification_question" not in r for r in owner_rows)


def test_private_answer_is_not_used_for_matching(world):
    browser, _, _ = world
    owner, finder = browser("olivia"), browser("asha")
    lost = make(owner, report("lost", "Wallet", "brown leather wallet"))
    make(finder, report("found", "Item", "something unrelated entirely",private_verification_detail="brown leather wallet inside", verification_question="What is inside?"))
    assert suggest(owner, lost).json()["data"]["suggestions"] == []


# ---------------- read-only: a score never decides anything ----------------
def test_suggesting_changes_no_report_and_creates_no_claim(world):
    browser, store, _ = world
    owner, *_ = seeded(browser)
    before = {k: dict(v) for k, v in store.rows.items()}
    for _ in range(3):
        assert suggest(owner, 1, limit=10).status_code == 200
    assert store.rows == before
    assert owner.get("/api/claims/incoming").json()["data"]["total"] == 0 and owner.get("/api/claims/mine").json()["data"]["total"] == 0


def test_a_perfect_score_does_not_resolve_anything(world):
    browser, store, _ = world
    owner, finder = browser("olivia"), browser("asha")
    lost = make(owner, report("lost", "Blue calculator", "scientific calculator"))
    f = make(finder, report("found", "Blue calculator", "scientific calculator"))
    s = suggest(owner, lost).json()["data"]["suggestions"][0]
    assert s["similarity"] > 0.99
    assert store.rows[lost]["status"] == "open" and store.rows[f]["status"] == "open"


def test_the_suggestion_route_is_get_only(world):
    browser, _, _ = world
    owner, *_ = seeded(browser)
    for method in ("post", "put", "patch", "delete"):
        assert getattr(owner, method)("/api/reports/1/suggestions").status_code in (404, 405)


# ---------------- failures fail safely ----------------
def test_database_unavailable_is_a_clear_503_not_an_empty_success(world):
    browser, store, _ = world
    owner, *_ = seeded(browser)
    store.fail = DatabaseUnavailable()
    r = suggest(owner, 1)
    assert r.status_code == 503 and r.json()["ok"] is False


def test_unavailable_matcher_is_a_503_and_leaves_the_rest_working(world):
    browser, store, app = world
    owner, *_ = seeded(browser)

    def broken():
        raise MatchingUnavailable()
    app.dependency_overrides[get_matching_service] = lambda: MatchingService(store, matcher_factory=broken)
    r = suggest(owner, 1)
    assert r.status_code == 503 and r.json()["error"]["code"] == "matching_unavailable"
    assert owner.get("/api/reports/1").status_code == 200


def test_default_factory_reports_missing_scikit_learn_as_unavailable(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "ml.matcher":
            raise ImportError("no sklearn")
        return real_import(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", fake_import)
    from services.matching_service import default_matcher_factory
    with pytest.raises(MatchingUnavailable):
        default_matcher_factory()


def test_ranking_is_deterministic_and_ties_break_by_id(world):
    browser, _, _ = world
    owner, finder = browser("olivia"), browser("asha")
    lost = make(owner, report("lost", "Blue calculator", "scientific"))
    ids = [make(finder, report("found", "Blue calculator", "scientific")) for _ in range(3)]
    first = [s["id"] for s in suggest(owner, lost, limit=10).json()["data"]["suggestions"]]
    assert first == sorted(ids) == [s["id"] for s in suggest(owner, lost, limit=10).json()["data"]["suggestions"]]


# ---------------- the SQL ----------------
def test_candidate_sql_is_parameterized_and_public_only():
    from repositories.report_store import MySQLReportStore

    class Cur:
        def __init__(self):
            self.calls = []

        def execute(self, sql, params=()):
            self.calls.append((sql, params))

        def fetchall(self):
            return []

    class Conn:
        def __init__(self, cur):
            self.cur = cur

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def cursor(self, **k):
            return self.cur

    cur = Cur()

    class DB:
        def connection(self):
            return Conn(cur)
    MySQLReportStore(DB()).list_candidates(report_type="found'; DROP TABLE reports;--", exclude_user_id=7, limit=25)
    sql, params = cur.calls[0]
    assert params == ("found'; DROP TABLE reports;--", 7, 25) and "DROP" not in sql and sql.count("%s") == 3
    assert "private_verification_detail" not in sql and "verification_question" not in sql and "user_id <> %s" in sql
    assert "'open', 'claim_pending'" in sql and "LIMIT %s" in sql
