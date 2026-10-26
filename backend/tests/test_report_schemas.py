from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from schemas.reports import ReportCreate, ReportQuery, ReportUpdate, StatusChange

TODAY = date.today()
LOST = {
    "report_type": "lost",
    "title": "Blue calculator",
    "category": "Electronics",
    "description": "Blue scientific calculator with a scratch.",
    "location": "Library",
    "event_date": TODAY.isoformat(),
}
FOUND = {**LOST, "report_type": "found", "private_verification_detail": "Sticker colour"}


def fields_failing(model, data):
    with pytest.raises(ValidationError) as err:
        model(**data)
    return {".".join(map(str, e["loc"])) for e in err.value.errors()} | {e["msg"] for e in err.value.errors()}


def test_valid_lost_and_found_reports():
    assert ReportCreate(**LOST).report_type == "lost"
    assert ReportCreate(**FOUND).private_verification_detail == "Sticker colour"


@pytest.mark.parametrize("missing", ["report_type", "title", "category", "description", "location", "event_date"])
def test_required_fields(missing):
    data = {k: v for k, v in LOST.items() if k != missing}
    assert missing in fields_failing(ReportCreate, data)


@pytest.mark.parametrize(
    "patch",
    [
        {"title": "ab"},
        {"title": "x" * 101},
        {"title": "   "},
        {"description": "too short"},
        {"description": "y" * 1001},
        {"category": "Weapons"},
        {"location": "The moon"},
        {"report_type": "stolen"},
        {"event_date": (TODAY + timedelta(days=1)).isoformat()},
        {"event_date": (TODAY - timedelta(days=800)).isoformat()},
        {"title": "Blue\x00calculator"},
    ],
)
def test_invalid_values_are_rejected(patch):
    with pytest.raises(ValidationError):
        ReportCreate(**{**LOST, **patch})


def test_found_needs_a_private_detail_and_lost_must_not_have_one():
    with pytest.raises(ValidationError, match="private detail"):
        ReportCreate(**{**FOUND, "private_verification_detail": None})
    with pytest.raises(ValidationError, match="only for found"):
        ReportCreate(**{**LOST, "private_verification_detail": "secret mark"})


@pytest.mark.parametrize(
    "text", ["Call me on 9876543210 please", "Roll no 2021 3456 7890", "mail me at a@b.com", "ID 1234-5678-9012"]
)
def test_phone_numbers_ids_and_emails_are_refused_in_public_text(text):
    with pytest.raises(ValidationError, match="phone number, ID number or email"):
        ReportCreate(**{**LOST, "description": f"Blue calculator. {text}"})


def test_ordinary_numbers_are_fine():
    assert ReportCreate(
        **{**LOST, "title": "Casio fx-991 calculator", "description": "Casio fx-991ES, 12 buttons, bought in 2024."}
    )


def test_the_private_detail_is_not_scanned_for_numbers():
    assert ReportCreate(**{**FOUND, "private_verification_detail": "Roll number ends 123456789"})


@pytest.mark.parametrize("extra", [{"user_id": 99}, {"status": "resolved"}, {"id": 5}, {"is_owner": True}])
def test_browser_cannot_inject_owner_status_or_id(extra):
    with pytest.raises(ValidationError, match="Extra inputs"):
        ReportCreate(**{**LOST, **extra})


def test_whitespace_is_trimmed():
    assert ReportCreate(**{**LOST, "title": "  Blue calculator  "}).title == "Blue calculator"


def test_update_needs_at_least_one_field_and_rejects_status_and_type():
    with pytest.raises(ValidationError, match="at least one field"):
        ReportUpdate()
    for bad in ({"status": "resolved"}, {"report_type": "found"}, {"user_id": 3}):
        with pytest.raises(ValidationError):
            ReportUpdate(**bad)
    assert ReportUpdate(title="New title").model_fields_set == {"title"}


def test_update_cannot_blank_a_required_field():
    with pytest.raises(ValidationError, match="cannot be empty"):
        ReportUpdate(title=None)


def test_status_change_only_allows_owner_statuses():
    assert StatusChange(status="resolved").status == "resolved"
    for bad in ("claim_pending", "deleted", ""):
        with pytest.raises(ValidationError):
            StatusChange(status=bad)


def test_query_defaults_and_cleaning():
    q = ReportQuery(q="  blue   ", category="", location="")
    assert (q.q, q.category, q.location, q.page, q.page_size) == ("blue", None, None, 1, 12)


@pytest.mark.parametrize(
    "bad",
    [
        {"page": 0},
        {"page": -1},
        {"page_size": 0},
        {"page_size": 51},
        {"type": "stolen"},
        {"status": "deleted"},
        {"since": 5},
        {"category": "Weapons"},
        {"location": "Moon"},
        {"q": "x" * 101},
        {"sort": "id"},
    ],
)
def test_invalid_query_parameters(bad):
    with pytest.raises(ValidationError):
        ReportQuery(**bad)
