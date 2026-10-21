"""The rules every lost-and-found dataset file must follow. Plain Python (standard library only)."""
import csv
from pathlib import Path

DATASET_DIR = Path(__file__).resolve().parent.parent

# One row = ONE report (a lost report or a found report), not a pair. Pairs are derived (see pairs.py).
COLUMNS = [
    "report_id",       # unique id of this report, e.g. S0001 (generated) or P001 (hand-written pilot)
    "role",            # "lost" or "found"
    "item_group_id",   # the real-world object. Reports with the same group id describe the SAME object (the ground truth)
    "confusable_set",  # a family of similar-looking objects (same type, colour, brand). Different groups in one set = hard negatives
    "category",        # one of the app categories (must match backend/core/constants.py)
    "title",
    "description",     # may be empty (incomplete report)
    "location",        # one of the app locations
    "event_date",      # date lost / found, ISO format YYYY-MM-DD
    "color",           # structured attribute stated in the report; empty if the report does not state it
    "brand",           # brand, model or variant stated in the report; empty if not stated
    "marks",           # distinguishing marks stated in the report (public text only); empty if none stated
    "completeness",    # see COMPLETENESS
    "source",          # see SOURCES. Always synthetic for now
    "split",           # see SPLITS
    "template_id",     # which wording template produced the text (generated data only; empty for hand-written)
]

MAX_SHORT_WORDS = 8
ROLES = ("lost", "found")
COMPLETENESS = {
    "complete": "title and description with colour/brand details",
    "short": "very short description (at most 8 words)",
    "no_attributes": "description without colour, brand or marks",
    "no_description": "title only (empty description)",
}
# Only synthetic sources are allowed for now. Real student data may be added later ONLY with documented
# permission and a separate source value; the validator will refuse anything else until then.
SOURCES = ("synthetic_handwritten", "synthetic_generated")
SPLITS = ("train", "validation", "test", "dev")  # "dev" = the small hand-written pilot, never used for evaluation
EVALUATION_SPLITS = ("train", "validation", "test")

# Must equal backend/core/constants.py (a test in research/tests checks this).
CATEGORIES = [
    "Electronics", "ID / Cards", "Books / Notes", "Bags / Wallets",
    "Keys", "Clothing / Accessories", "Water bottles / Lunch boxes", "Other",
]
LOCATIONS = [
    "Library", "Canteen", "Hostel area", "Main gate", "Classroom block",
    "Computer lab", "Sports ground", "Parking",
]


def read_rows(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_rows(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
