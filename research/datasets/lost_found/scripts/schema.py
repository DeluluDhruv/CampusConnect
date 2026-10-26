import csv
from pathlib import Path

DATASET_DIR = Path(__file__).resolve().parent.parent

COLUMNS = [
    "report_id",
    "role",
    "item_group_id",
    "confusable_set",
    "category",
    "title",
    "description",
    "location",
    "event_date",
    "color",
    "brand",
    "marks",
    "completeness",
    "source",
    "split",
    "template_id",
]

MAX_SHORT_WORDS = 8
ROLES = ("lost", "found")
COMPLETENESS = {
    "complete": "title and description with colour/brand details",
    "short": "very short description (at most 8 words)",
    "no_attributes": "description without colour, brand or marks",
    "no_description": "title only (empty description)",
}
SOURCES = ("synthetic_handwritten", "synthetic_generated")
SPLITS = ("train", "validation", "test", "dev")
EVALUATION_SPLITS = ("train", "validation", "test")

CATEGORIES = [
    "Electronics",
    "ID / Cards",
    "Books / Notes",
    "Bags / Wallets",
    "Keys",
    "Clothing / Accessories",
    "Water bottles / Lunch boxes",
    "Other",
]
LOCATIONS = [
    "Library",
    "Canteen",
    "Hostel area",
    "Main gate",
    "Classroom block",
    "Computer lab",
    "Sports ground",
    "Parking",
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
