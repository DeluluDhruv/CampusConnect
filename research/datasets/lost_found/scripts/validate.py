"""Check a dataset file against the rules, and measure what it contains.

Run from the project root (standard library only):
    python research/datasets/lost_found/scripts/validate.py                      checks every dataset file
    python research/datasets/lost_found/scripts/validate.py <file.csv> --stats   also prints measured statistics

Exit code 0 = no problems found, 1 = problems found (each one is printed).
Every number printed here is COUNTED from the file. Nothing is estimated or typed in by hand.
"""
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pairs import label_pair  # noqa: E402
from schema import (  # noqa: E402
    CATEGORIES, COLUMNS, COMPLETENESS, MAX_SHORT_WORDS, DATASET_DIR, EVALUATION_SPLITS, LOCATIONS, ROLES, SOURCES, SPLITS, read_rows,
)

NO_TEMPLATE = "NONE"
PHONE_LIKE = re.compile(r"\d{9,}")
EMAIL_LIKE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
DEFAULT_FILES = [DATASET_DIR / "pilot_handwritten_v1.csv", DATASET_DIR / "synthetic_v1" / "reports.csv"]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def check_rows(rows: list[dict], *, expect_eval_splits: bool) -> list[str]:
    """Return a list of human-readable problems. Empty list = the file passes."""
    problems: list[str] = []
    if not rows:
        return ["the file has no rows"]
    if list(rows[0].keys()) != COLUMNS:
        return [f"columns are {list(rows[0].keys())}, expected {COLUMNS}"]

    seen_ids: set[str] = set()
    for i, r in enumerate(rows, start=2):  # line 1 is the header
        where = f"line {i} ({r['report_id']})"
        if not r["report_id"] or r["report_id"] in seen_ids:
            problems.append(f"{where}: report_id missing or duplicated")
        seen_ids.add(r["report_id"])
        for column, allowed in (("role", ROLES), ("source", SOURCES), ("split", SPLITS), ("category", CATEGORIES),
                                ("location", LOCATIONS), ("completeness", tuple(COMPLETENESS))):
            if r[column] not in allowed:
                problems.append(f"{where}: {column} {r[column]!r} is not allowed")
        for column in ("item_group_id", "confusable_set", "title"):
            if not r[column].strip():
                problems.append(f"{where}: {column} is empty")
        try:
            date.fromisoformat(r["event_date"])
        except ValueError:
            problems.append(f"{where}: event_date {r['event_date']!r} is not YYYY-MM-DD")
        # Privacy: a dataset about lost property must never contain personal contact details.
        for column in ("title", "description", "marks", "brand"):
            if PHONE_LIKE.search(re.sub(r"[\s\-.]", "", r[column])) or EMAIL_LIKE.search(r[column]):
                problems.append(f"{where}: {column} looks like it contains a phone/ID number or email address")
        # The completeness label must agree with the row.
        kind = r["completeness"]
        if kind == "no_description" and r["description"].strip():
            problems.append(f"{where}: completeness no_description but the description is not empty")
        if kind != "no_description" and not r["description"].strip():
            problems.append(f"{where}: description is empty but completeness is {kind}")
        if kind == "short" and len(r["description"].split()) > MAX_SHORT_WORDS:
            problems.append(f"{where}: completeness short but the description has more than {MAX_SHORT_WORDS} words")
        if kind == "no_attributes" and (r["color"] or r["brand"] or r["marks"]):
            problems.append(f"{where}: completeness no_attributes but colour/brand/marks are filled in")
        if r["source"] == "synthetic_generated" and not r["template_id"]:
            problems.append(f"{where}: generated rows must record their template_id")

    # ---- each object (item_group_id) must be consistent ----
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[r["item_group_id"]].append(r)
    for gid, members in groups.items():
        for column in ("confusable_set", "category", "split"):
            if len({m[column] for m in members}) > 1:
                problems.append(f"group {gid}: reports disagree about {column}")

    # ---- leakage checks (the point of keeping splits apart) ----
    sets: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        sets[r["confusable_set"]].add(r["split"])
    for cs, splits in sets.items():
        if len(splits) > 1:
            problems.append(f"LEAK: confusable_set {cs} appears in several splits {sorted(splits)}")
    if expect_eval_splits:
        used = {r["split"] for r in rows}
        if not set(EVALUATION_SPLITS) <= used:
            problems.append(f"missing splits: {sorted(set(EVALUATION_SPLITS) - used)}")
        if "dev" in used:
            problems.append("an evaluation dataset must not contain 'dev' rows")
        templates: dict[str, set[str]] = defaultdict(set)
        for r in rows:
            if r["template_id"] and r["template_id"] != NO_TEMPLATE:  # "NONE" marks an empty description: no wording to leak
                templates[r["template_id"]].add(r["split"])
        for tid, splits in templates.items():
            if len(splits) > 1:
                problems.append(f"LEAK: wording template {tid} is used in several splits {sorted(splits)}")
        texts: dict[tuple, set[str]] = defaultdict(set)
        for r in rows:
            key = (_norm(r["title"]), _norm(r["description"]), _norm(r["brand"]), _norm(r["color"]), _norm(r["marks"]))
            texts[key].add(r["split"])
        for key, splits in texts.items():
            if len(splits) > 1:
                problems.append(f"LEAK: identical report text appears in several splits {sorted(splits)}: {key[0]!r}")
    else:
        if {r["split"] for r in rows} != {"dev"}:
            problems.append("the pilot file must use split 'dev' only")

    # ---- required composition ----
    kinds = Counter(r["completeness"] for r in rows)
    for kind in COMPLETENESS:
        if kinds[kind] == 0:
            problems.append(f"composition: no '{kind}' (incomplete) reports")
    splits_to_check = EVALUATION_SPLITS if expect_eval_splits else ("dev",)
    for split in splits_to_check:
        stats = pair_stats(rows, split)
        for label in ("match", "hard_negative", "easy_negative"):
            if stats[label] == 0:
                problems.append(f"composition: split {split} has no {label} pairs")
        if stats["lost_without_match"] == 0:
            problems.append(f"composition: split {split} has no lost report without a match (needed to choose a threshold)")
        if stats["found_without_match"] == 0:
            problems.append(f"composition: split {split} has no distractor found reports")
    # every matching group needs different wording on its two sides (otherwise matching is trivial)
    for gid, members in groups.items():
        lost = [m for m in members if m["role"] == "lost"]
        found = [m for m in members if m["role"] == "found"]
        for l, f in product(lost, found):
            if _norm(l["title"] + l["description"]) == _norm(f["title"] + f["description"]):
                problems.append(f"group {gid}: lost and found text are identical")
    return problems


def pair_stats(rows: list[dict], split: str) -> Counter:
    """Count lost/found pair labels inside one split, plus reports that have no counterpart."""
    lost = [r for r in rows if r["split"] == split and r["role"] == "lost"]
    found = [r for r in rows if r["split"] == split and r["role"] == "found"]
    stats: Counter = Counter()
    for l, f in product(lost, found):
        stats[label_pair(l, f)] += 1
    found_groups = {f["item_group_id"] for f in found}
    lost_groups = {l["item_group_id"] for l in lost}
    stats["lost_without_match"] = sum(1 for l in lost if l["item_group_id"] not in found_groups)
    stats["found_without_match"] = sum(1 for f in found if f["item_group_id"] not in lost_groups)
    return stats


def measure(rows: list[dict]) -> dict:
    """Statistics counted from the rows. Used for the dataset card; never typed by hand."""
    out: dict = {"reports": len(rows), "item_groups": len({r["item_group_id"] for r in rows}),
                 "confusable_sets": len({r["confusable_set"] for r in rows}), "by_split": {}}
    for split in SPLITS:
        part = [r for r in rows if r["split"] == split]
        if not part:
            continue
        out["by_split"][split] = {
            "reports": len(part), "lost": sum(r["role"] == "lost" for r in part), "found": sum(r["role"] == "found" for r in part),
            "item_groups": len({r["item_group_id"] for r in part}), "confusable_sets": len({r["confusable_set"] for r in part}),
            "completeness": dict(Counter(r["completeness"] for r in part)),
            "pairs": {k: v for k, v in sorted(pair_stats(rows, split).items())},
        }
    out["categories"] = dict(Counter(r["category"] for r in rows))
    return out


def main(argv: list[str]) -> int:
    files = [Path(a) for a in argv if not a.startswith("--")] or DEFAULT_FILES
    exit_code = 0
    for path in files:
        if not path.exists():
            print(f"MISSING {path}")
            exit_code = 1
            continue
        rows = read_rows(path)
        eval_file = path.name == "reports.csv"
        problems = check_rows(rows, expect_eval_splits=eval_file)
        status = "OK" if not problems else f"{len(problems)} PROBLEM(S)"
        print(f"{path.relative_to(DATASET_DIR.parent.parent.parent) if DATASET_DIR.parent.parent.parent in path.parents else path}: {status}")
        for p in problems[:50]:
            print("  -", p)
        if problems:
            exit_code = 1
        if "--stats" in argv:
            import json
            print(json.dumps(measure(rows), indent=2))
    return exit_code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
