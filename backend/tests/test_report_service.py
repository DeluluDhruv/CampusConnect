"""Rules of the report service, using the in-memory test double (fakes.py). No MySQL, no HTTP."""
from datetime import date, timedelta

import pytest

from fakes import FakeReportStore
from schemas.reports import ReportCreate, ReportQuery, ReportUpdate
from services.photo_service import PhotoStorage
from services.report_service import (
    InvalidStatusChange, NotEditable, NotYourReport, ReportNotFound, ReportService,
)

ASHA = {"id": 1, "email": "asha@example.test", "display_name": "Asha", "role": "student"}
BEN = {"id": 2, "email": "ben@example.test", "display_name": "Ben", "role": "student"}
TODAY = date.today()


def body(**patch):
    data = {"report_type": "lost", "title": "Blue calculator", "category": "Electronics",
            "description": "Blue scientific calculator with a scratch.", "location": "Library", "event_date": TODAY}
    return ReportCreate(**{**data, **patch})


@pytest.fixture
def service(tmp_path):
    return ReportService(FakeReportStore(), PhotoStorage(tmp_path / "photos"))


def test_owner_comes_from_the_session_and_report_starts_open(service):
    r = service.create(ASHA, body())
    assert r["is_owner"] is True and r["status"] == "open" and service.store.rows[r["id"]]["user_id"] == 1


def test_lost_and_found_are_both_stored_with_their_type(service):
    lost = service.create(ASHA, body())
    found = service.create(BEN, body(report_type="found", private_verification_detail="Sticker colour"))
    assert (lost["report_type"], found["report_type"]) == ("lost", "found")


def test_private_detail_is_only_visible_to_the_owner(service):
    r = service.create(BEN, body(report_type="found", private_verification_detail="Sticker colour"))
    assert service.get(r["id"], BEN)["private_verification_detail"] == "Sticker colour"
    for viewer in (ASHA, None):
        seen = service.get(r["id"], viewer)
        assert seen["private_verification_detail"] is None and seen["is_owner"] is False
    listing = service.list_public(ReportQuery())
    assert "Sticker colour" not in str(listing)


def test_missing_report_is_not_found(service):
    with pytest.raises(ReportNotFound):
        service.get(999, None)


def test_public_list_hides_closed_reports_but_owner_sees_them(service):
    r = service.create(ASHA, body())
    service.change_status(ASHA, r["id"], "closed")
    assert service.list_public(ReportQuery())["total"] == 0
    assert service.list_mine(ASHA, ReportQuery())["total"] == 1
    with pytest.raises(ReportNotFound):
        service.get(r["id"], BEN)          # others get a plain "not found"
    assert service.get(r["id"], ASHA)["status"] == "closed"


def test_list_mine_only_contains_my_reports(service):
    service.create(ASHA, body())
    service.create(BEN, body(title="Ben's bottle"))
    assert [i["title"] for i in service.list_mine(BEN, ReportQuery())["items"]] == ["Ben's bottle"]


def test_search_and_filters(service):
    service.create(ASHA, body(title="Blue calculator", category="Electronics", location="Library"))
    service.create(ASHA, body(title="Black bottle", category="Water bottles / Lunch boxes", location="Canteen",
                              description="Steel bottle with a dent near the bottom."))
    service.create(BEN, body(report_type="found", title="Blue umbrella", category="Other", location="Main gate",
                             description="Folding umbrella with a wooden handle.",
                             private_verification_detail="Handle mark", event_date=TODAY - timedelta(days=40)))
    titles = lambda **q: sorted(i["title"] for i in service.list_public(ReportQuery(**q))["items"])
    assert titles(q="blue") == ["Blue calculator", "Blue umbrella"]
    assert titles(q="blue scratch") == ["Blue calculator"]        # every word must match (title or description)
    assert titles(q="library") == []                                # search covers title and description only, not location
    assert titles(q="dent") == ["Black bottle"]                 # matches the description too
    assert titles(type="found") == ["Blue umbrella"]
    assert titles(category="Electronics") == ["Blue calculator"]
    assert titles(location="Canteen") == ["Black bottle"]
    assert titles(since=30) == ["Black bottle", "Blue calculator"]
    assert titles(since=90) == ["Black bottle", "Blue calculator", "Blue umbrella"]
    assert titles(q="nothing-matches") == []


def test_pagination(service):
    for i in range(30):
        service.create(ASHA, body(title=f"Item number {i:02d}"))
    page1 = service.list_public(ReportQuery(page=1, page_size=12))
    page3 = service.list_public(ReportQuery(page=3, page_size=12))
    beyond = service.list_public(ReportQuery(page=9, page_size=12))
    assert (page1["total"], page1["total_pages"], len(page1["items"]), len(page3["items"]), beyond["items"]) == (30, 3, 12, 6, [])
    assert page1["items"][0]["title"] == "Item number 29"      # newest first


def test_only_the_owner_can_edit(service):
    r = service.create(ASHA, body())
    with pytest.raises(NotYourReport):
        service.update(BEN, r["id"], ReportUpdate(title="Hijacked title"))
    assert service.store.rows[r["id"]]["title"] == "Blue calculator"
    assert service.update(ASHA, r["id"], ReportUpdate(title="Updated title"))["title"] == "Updated title"


def test_cannot_edit_missing_reports(service):
    with pytest.raises(ReportNotFound):
        service.update(ASHA, 404, ReportUpdate(title="Whatever title"))


def test_editing_cannot_change_type_or_owner_or_status(service):
    r = service.create(ASHA, body())
    with pytest.raises(Exception):
        ReportUpdate(report_type="found")
    service.update(ASHA, r["id"], ReportUpdate(description="A newer, longer description."))
    row = service.store.rows[r["id"]]
    assert (row["user_id"], row["report_type"], row["status"]) == (1, "lost", "open")


def test_private_detail_rules_on_update(service):
    lost = service.create(ASHA, body())
    found = service.create(ASHA, body(report_type="found", private_verification_detail="Sticker colour"))
    with pytest.raises(Exception, match="Some fields are invalid"):
        service.update(ASHA, lost["id"], ReportUpdate(private_verification_detail="secret"))
    with pytest.raises(Exception, match="Some fields are invalid"):
        service.update(ASHA, found["id"], ReportUpdate(private_verification_detail=None))
    assert service.update(ASHA, found["id"], ReportUpdate(private_verification_detail="New detail"))["private_verification_detail"] == "New detail"


def test_status_transitions(service):
    r = service.create(ASHA, body())
    rid = r["id"]
    assert service.change_status(ASHA, rid, "closed")["status"] == "closed"
    assert service.change_status(ASHA, rid, "open")["status"] == "open"      # reopen
    done = service.change_status(ASHA, rid, "resolved")
    assert done["status"] == "resolved" and done["resolved_at"] is not None
    for target in ("open", "closed", "resolved"):
        with pytest.raises(InvalidStatusChange):
            service.change_status(ASHA, rid, target)                           # resolved is final


def test_only_the_owner_can_change_status(service):
    r = service.create(ASHA, body())
    with pytest.raises(NotYourReport):
        service.change_status(BEN, r["id"], "resolved")
    assert service.store.rows[r["id"]]["status"] == "open"


def test_nobody_can_set_claim_pending_through_the_owner_route(service):
    r = service.create(ASHA, body())
    with pytest.raises(InvalidStatusChange):
        service.change_status(ASHA, r["id"], "claim_pending")


def test_closed_or_resolved_reports_cannot_be_edited(service):
    r = service.create(ASHA, body())
    service.change_status(ASHA, r["id"], "closed")
    with pytest.raises(NotEditable):
        service.update(ASHA, r["id"], ReportUpdate(title="Edited while closed"))


def test_database_errors_propagate_without_pretending_success(service):
    service.store.fail = RuntimeError("db down")
    with pytest.raises(RuntimeError):
        service.create(ASHA, body())
    assert service.store.rows == {}
