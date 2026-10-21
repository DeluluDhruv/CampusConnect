"""Guards against the frontend and backend disagreeing about the allowed lists (categories, locations, types, statuses)."""
import re
from pathlib import Path

from core.constants import CATEGORIES, LOCATIONS, REPORT_STATUSES, REPORT_TYPES

OPTIONS_JS = Path(__file__).resolve().parents[2] / "frontend" / "src" / "data" / "options.js"


def js_array(name: str) -> list[str]:
    block = re.search(rf"export const {name} = \[(.*?)\]", OPTIONS_JS.read_text(encoding="utf-8"), re.S).group(1)
    return re.findall(r"'([^']+)'", block)


def js_object_keys(name: str) -> list[str]:
    block = re.search(rf"export const {name} = \{{(.*?)\}}", OPTIONS_JS.read_text(encoding="utf-8"), re.S).group(1)
    return re.findall(r"(\w+):", block)


def test_options_file_exists():
    assert OPTIONS_JS.is_file()


def test_categories_and_locations_match():
    assert js_array("CATEGORIES") == CATEGORIES
    assert js_array("LOCATIONS") == LOCATIONS


def test_claim_statuses_match():
    assert js_object_keys("CLAIM_STATUSES") == ["pending", "approved", "rejected", "withdrawn"]


def test_types_and_statuses_match():
    assert js_object_keys("REPORT_TYPES") == list(REPORT_TYPES)
    assert js_object_keys("STATUSES") == list(REPORT_STATUSES)
