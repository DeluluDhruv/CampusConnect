"""HTTP-level tests of the report routes. Auth AND the report store are in-memory TEST DOUBLES (fakes.py) injected
through dependency overrides: these check routing, validation, authorization and error handling, NOT MySQL."""
import io
from datetime import date

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from api.deps import get_auth_service, get_report_service
from conftest import CSRF_HEADERS, make_settings
from db.connection import DatabaseUnavailable
from fakes import FakeReportStore, make_service
from main import create_app
from services.photo_service import PhotoStorage
from services.report_service import ReportService

TODAY = date.today().isoformat()
LOST = {"report_type": "lost", "title": "Blue calculator", "category": "Electronics",
        "description": "Blue scientific calculator with a scratch.", "location": "Library", "event_date": TODAY}
FOUND = {**LOST, "report_type": "found", "title": "Calculator (blue)", "private_verification_detail": "Sticker colour"}
USER = {"display_name": "Asha", "email": "asha@example.test", "password": "a-good-password"}
OTHER = {"display_name": "Ben", "email": "ben@example.test", "password": "a-good-password"}


@pytest.fixture
def world(tmp_path):
    auth, _, _ = make_service()
    store = FakeReportStore()
    reports = ReportService(store, PhotoStorage(tmp_path / "photos"))
    app = create_app(make_settings(upload_dir=tmp_path / "photos"))
    app.dependency_overrides[get_auth_service] = lambda: auth
    app.dependency_overrides[get_report_service] = lambda: reports

    def browser(account=None):
        c = TestClient(app, headers=CSRF_HEADERS)
        if account:
            assert c.post("/api/auth/register", json=account).status_code == 201
        return c
    return browser, store, tmp_path


def png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (60, 40), (10, 120, 200)).save(buf, format="PNG")
    return buf.getvalue()


# ---------- authentication required ----------
@pytest.mark.parametrize("method,path,kwargs", [
    ("post", "/api/reports", {"json": LOST}), ("get", "/api/reports/mine", {}), ("patch", "/api/reports/1", {"json": {"title": "New title"}}),
    ("post", "/api/reports/1/status", {"json": {"status": "closed"}}), ("post", "/api/reports/1/photo", {"files": {"file": ("a.png", b"x", "image/png")}}),
    ("delete", "/api/reports/1/photo", {}),
])
def test_changing_things_needs_login(world, method, path, kwargs):
    browser, _, _ = world
    r = getattr(browser(), method)(path, **kwargs)
    assert r.status_code == 401 and r.json()["error"]["code"] == "not_authenticated"


# ---------- create ----------
def test_create_lost_and_found(world):
    browser, store, _ = world
    a = browser(USER)
    r = a.post("/api/reports", json=LOST)
    assert r.status_code == 201
    rep = r.json()["data"]["report"]
    assert (rep["report_type"], rep["status"], rep["is_owner"]) == ("lost", "open", True)
    assert store.rows[rep["id"]]["user_id"] == 1
    f = a.post("/api/reports", json=FOUND).json()["data"]["report"]
    assert f["report_type"] == "found" and f["private_verification_detail"] == "Sticker colour"


def test_owner_is_never_taken_from_the_request(world):
    browser, store, _ = world
    a = browser(USER)
    r = a.post("/api/reports", json={**LOST, "user_id": 42})
    assert r.status_code == 422 and store.rows == {}
    r = a.post("/api/reports", json={**LOST, "status": "resolved"})
    assert r.status_code == 422


@pytest.mark.parametrize("patch,field", [({"title": "ab"}, "title"), ({"category": "Weapons"}, "category"), ({"location": "Moon"}, "location"),
                                           ({"event_date": "2999-01-01"}, "event_date"), ({"description": "short"}, "description"),
                                           ({"report_type": "stolen"}, "report_type")])
def test_invalid_creation_is_422_with_the_field_named(world, patch, field):
    browser, store, _ = world
    r = browser(USER).post("/api/reports", json={**LOST, **patch})
    assert r.status_code == 422 and field in {f["field"] for f in r.json()["error"]["fields"]} and store.rows == {}


def test_missing_required_fields(world):
    r = world[0](USER).post("/api/reports", json={"report_type": "lost"})
    names = {f["field"] for f in r.json()["error"]["fields"]}
    assert {"title", "category", "description", "location", "event_date"} <= names


def test_found_report_without_private_detail_is_refused(world):
    r = world[0](USER).post("/api/reports", json={**FOUND, "private_verification_detail": ""})
    assert r.status_code == 422


# ---------- read / search / pagination ----------
def test_public_can_browse_and_view_details_without_login(world):
    browser, _, _ = world
    rid = browser(USER).post("/api/reports", json=FOUND).json()["data"]["report"]["id"]
    anon = browser()
    listing = anon.get("/api/reports").json()["data"]
    assert listing["total"] == 1 and listing["items"][0]["id"] == rid
    detail = anon.get(f"/api/reports/{rid}").json()["data"]["report"]
    assert detail["is_owner"] is False and detail["private_verification_detail"] is None
    assert "Sticker colour" not in anon.get("/api/reports").text + anon.get(f"/api/reports/{rid}").text


def test_search_filter_and_pagination_over_http(world):
    browser, _, _ = world
    a = browser(USER)
    for i in range(14):
        a.post("/api/reports", json={**LOST, "title": f"Calculator number {i:02d}"})
    a.post("/api/reports", json={**FOUND, "title": "Red umbrella", "category": "Other", "description": "Red umbrella with a wooden handle."})
    anon = browser()
    assert anon.get("/api/reports", params={"type": "found"}).json()["data"]["total"] == 1
    assert anon.get("/api/reports", params={"q": "umbrella"}).json()["data"]["items"][0]["title"] == "Red umbrella"
    assert anon.get("/api/reports", params={"category": "Other"}).json()["data"]["total"] == 1
    p2 = anon.get("/api/reports", params={"page": 2, "page_size": 10}).json()["data"]
    assert (p2["total"], p2["total_pages"], len(p2["items"]), p2["page"]) == (15, 2, 5, 2)


@pytest.mark.parametrize("params", [{"page": 0}, {"page_size": 51}, {"type": "stolen"}, {"status": "deleted"}, {"since": 5},
                                      {"category": "Weapons"}, {"page": "abc"}, {"unknown": "x"}])
def test_invalid_query_parameters_are_422(world, params):
    r = world[0]().get("/api/reports", params=params)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize("bad_id", ["abc", "0", "-5", "1.5"])
def test_invalid_report_ids_are_422(world, bad_id):
    assert world[0]().get(f"/api/reports/{bad_id}").status_code == 422


def test_unknown_report_is_404(world):
    r = world[0]().get("/api/reports/9999")
    assert r.status_code == 404 and r.json()["error"] == {"code": "report_not_found", "message": "Report not found."}


def test_mine_is_not_confused_with_an_id_and_shows_only_my_reports(world):
    browser, _, _ = world
    a, b = browser(USER), browser(OTHER)
    a.post("/api/reports", json=LOST)
    b.post("/api/reports", json={**LOST, "title": "Ben's bottle"})
    assert [i["title"] for i in a.get("/api/reports/mine").json()["data"]["items"]] == ["Blue calculator"]


# ---------- ownership ----------
def test_other_users_cannot_edit_or_change_status_or_photo(world):
    browser, store, _ = world
    a, b = browser(USER), browser(OTHER)
    rid = a.post("/api/reports", json=LOST).json()["data"]["report"]["id"]
    for r in (b.patch(f"/api/reports/{rid}", json={"title": "Hijacked title"}),
              b.post(f"/api/reports/{rid}/status", json={"status": "resolved"}),
              b.post(f"/api/reports/{rid}/photo", files={"file": ("a.png", png_bytes(), "image/png")}),
              b.delete(f"/api/reports/{rid}/photo")):
        assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    assert store.rows[rid]["title"] == "Blue calculator" and store.rows[rid]["status"] == "open"


def test_changing_the_id_in_the_url_does_not_bypass_ownership(world):
    browser, store, _ = world
    a, b = browser(USER), browser(OTHER)
    a.post("/api/reports", json=LOST)                                   # id 1 belongs to Asha
    b_id = b.post("/api/reports", json={**LOST, "title": "Ben's item"}).json()["data"]["report"]["id"]
    assert b.patch("/api/reports/1", json={"title": "Taking over"}).status_code == 403
    assert b.patch(f"/api/reports/{b_id}", json={"title": "My own edit"}).status_code == 200


def test_edit_changes_only_allowed_fields(world):
    browser, store, _ = world
    a = browser(USER)
    rid = a.post("/api/reports", json=LOST).json()["data"]["report"]["id"]
    r = a.patch(f"/api/reports/{rid}", json={"title": "Updated title", "location": "Canteen"})
    assert r.status_code == 200 and r.json()["data"]["report"]["location"] == "Canteen"
    for forbidden in ({"user_id": 9}, {"status": "resolved"}, {"report_type": "found"}, {}):
        assert a.patch(f"/api/reports/{rid}", json=forbidden).status_code == 422
    assert store.rows[rid]["user_id"] == 1 and store.rows[rid]["report_type"] == "lost"


def test_status_flow_over_http(world):
    browser, _, _ = world
    a, anon = browser(USER), browser()
    rid = a.post("/api/reports", json=LOST).json()["data"]["report"]["id"]
    assert a.post(f"/api/reports/{rid}/status", json={"status": "closed"}).json()["data"]["report"]["status"] == "closed"
    assert anon.get(f"/api/reports/{rid}").status_code == 404 and a.get(f"/api/reports/{rid}").status_code == 200
    assert a.post(f"/api/reports/{rid}/status", json={"status": "open"}).status_code == 200
    done = a.post(f"/api/reports/{rid}/status", json={"status": "resolved"}).json()["data"]["report"]
    assert done["status"] == "resolved" and done["resolved_at"]
    again = a.post(f"/api/reports/{rid}/status", json={"status": "open"})
    assert again.status_code == 409 and again.json()["error"]["code"] == "invalid_status_change"
    assert a.post(f"/api/reports/{rid}/status", json={"status": "claim_pending"}).status_code == 422
    assert a.patch(f"/api/reports/{rid}", json={"title": "Edit after resolve"}).status_code == 409


def test_nothing_can_be_deleted(world):
    browser, _, _ = world
    a = browser(USER)
    rid = a.post("/api/reports", json=LOST).json()["data"]["report"]["id"]
    assert a.delete(f"/api/reports/{rid}").status_code == 405


# ---------- database problems ----------
def test_database_failure_gives_a_safe_503_and_no_fake_success(world):
    browser, store, _ = world
    a = browser(USER)
    store.fail = DatabaseUnavailable()
    r = a.post("/api/reports", json=LOST)
    assert r.status_code == 503 and r.json()["error"]["code"] == "database_unavailable"
    assert browser().get("/api/reports").status_code == 503
    store.fail = None
    assert store.rows == {}


def test_without_any_database_the_real_wiring_fails_safely(client):
    assert client.get("/api/reports").status_code == 503
    assert client.get("/api/reports/1").status_code == 503
    assert client.post("/api/reports", json=LOST).status_code == 401  # not logged in is checked first


def test_report_responses_never_include_the_owner_id_or_contact_data(world):
    browser, _, _ = world
    a = browser(USER)
    text = a.post("/api/reports", json=LOST).text + a.get("/api/reports").text
    assert "user_id" not in text and "asha@example.test" not in text and "contact" not in text


# ---------- photos ----------
def test_photo_upload_serve_replace_and_remove(world):
    browser, store, tmp = world
    a, anon = browser(USER), browser()
    rid = a.post("/api/reports", json=LOST).json()["data"]["report"]["id"]
    assert anon.get(f"/api/reports/{rid}/photo").status_code == 404           # no photo yet
    up = a.post(f"/api/reports/{rid}/photo", files={"file": ("../../evil.png", png_bytes(), "image/png")})
    assert up.status_code == 200 and up.json()["data"]["report"]["has_photo"] is True
    stored = store.rows[rid]["photo_path"]
    assert len(stored) == 36 and "evil" not in stored and (tmp / "photos" / stored).is_file()
    shown = anon.get(f"/api/reports/{rid}/photo")
    assert shown.status_code == 200 and shown.headers["content-type"] == "image/jpeg" and shown.headers["x-content-type-options"] == "nosniff"
    assert Image.open(io.BytesIO(shown.content)).format == "JPEG"
    a.post(f"/api/reports/{rid}/photo", files={"file": ("b.png", png_bytes(), "image/png")})
    assert not (tmp / "photos" / stored).exists()                              # the old file was removed
    assert a.delete(f"/api/reports/{rid}/photo").json()["data"]["report"]["has_photo"] is False
    assert anon.get(f"/api/reports/{rid}/photo").status_code == 404


def test_photo_must_be_a_real_image(world):
    browser, store, tmp = world
    a = browser(USER)
    rid = a.post("/api/reports", json=LOST).json()["data"]["report"]["id"]
    for name, data, ctype in (("a.png", b"<script>alert(1)</script>", "image/png"), ("a.jpg", b"", "image/jpeg"),
                              ("a.php", b"<?php echo 1;?>", "application/x-php")):
        r = a.post(f"/api/reports/{rid}/photo", files={"file": (name, data, ctype)})
        assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_photo"
    assert store.rows[rid]["photo_path"] is None
    assert not (tmp / "photos").exists() or list((tmp / "photos").iterdir()) == []  # nothing was written to disk


def test_photo_too_big_is_413(world):
    browser, _, _ = world
    a = browser(USER)
    rid = a.post("/api/reports", json=LOST).json()["data"]["report"]["id"]
    r = a.post(f"/api/reports/{rid}/photo", files={"file": ("big.jpg", b"\xff\xd8" + b"0" * (5 * 1024 * 1024 + 10), "image/jpeg")})
    assert r.status_code == 413


def test_photo_of_a_closed_report_is_hidden_from_others(world):
    browser, _, _ = world
    a, anon = browser(USER), browser()
    rid = a.post("/api/reports", json=LOST).json()["data"]["report"]["id"]
    a.post(f"/api/reports/{rid}/photo", files={"file": ("a.png", png_bytes(), "image/png")})
    a.post(f"/api/reports/{rid}/status", json={"status": "closed"})
    assert anon.get(f"/api/reports/{rid}/photo").status_code == 404 and a.get(f"/api/reports/{rid}/photo").status_code == 200


def test_missing_file_on_disk_is_a_clean_404(world):
    browser, store, tmp = world
    a = browser(USER)
    rid = a.post("/api/reports", json=LOST).json()["data"]["report"]["id"]
    a.post(f"/api/reports/{rid}/photo", files={"file": ("a.png", png_bytes(), "image/png")})
    (tmp / "photos" / store.rows[rid]["photo_path"]).unlink()
    assert a.get(f"/api/reports/{rid}/photo").status_code == 404


def test_csrf_protection_covers_report_routes(world):
    browser, _, _ = world
    a = browser(USER)
    a.headers.pop("X-Requested-With")
    assert a.post("/api/reports", json=LOST).status_code == 403
