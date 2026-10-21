"""Tests for the lost-and-found DATASET tooling (Phase 7). Pure Python, no database, no network, no ML libraries.

Run from the project root:   backend/.venv/Scripts/python.exe -m pytest research/tests -q
"""
import copy
import importlib.util
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import pytest

import generate_synthetic as gen
import pairs
import schema
import validate

ROOT = Path(__file__).resolve().parents[2]
PILOT = schema.DATASET_DIR / "pilot_handwritten_v1.csv"
SYNTHETIC = schema.DATASET_DIR / "synthetic_v1" / "reports.csv"
MANIFEST = schema.DATASET_DIR / "synthetic_v1" / "MANIFEST.json"


@pytest.fixture(scope="module")
def synthetic():
    return schema.read_rows(SYNTHETIC)


@pytest.fixture(scope="module")
def pilot():
    return schema.read_rows(PILOT)


def check_eval(rows):
    return validate.check_rows(rows, expect_eval_splits=True)


def mutated(rows, **kwargs):
    """A deep copy of the rows with some modification applied by the caller (to test that the validator notices)."""
    return copy.deepcopy(rows)


# ------------------------------------------------------------------ the real files pass
def test_files_exist():
    assert PILOT.is_file() and SYNTHETIC.is_file() and MANIFEST.is_file()


def test_pilot_passes_validation(pilot):
    assert validate.check_rows(pilot, expect_eval_splits=False) == []


def test_synthetic_passes_validation(synthetic):
    assert check_eval(synthetic) == []


def test_columns_are_exactly_the_schema(pilot, synthetic):
    assert list(pilot[0]) == schema.COLUMNS and list(synthetic[0]) == schema.COLUMNS


# ------------------------------------------------------------------ consistency with the application
def test_categories_and_locations_match_the_backend():
    path = ROOT / "backend" / "core" / "constants.py"
    spec = importlib.util.spec_from_file_location("backend_constants", path)
    constants = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(constants)
    assert schema.CATEGORIES == constants.CATEGORIES and schema.LOCATIONS == constants.LOCATIONS


def test_every_catalogue_item_uses_an_app_category():
    assert {item["category"] for item in gen.CATALOGUE} <= set(schema.CATEGORIES)


# ------------------------------------------------------------------ honesty about the data
def test_everything_is_labelled_synthetic(pilot, synthetic):
    assert {r["source"] for r in pilot} == {"synthetic_handwritten"}
    assert {r["source"] for r in synthetic} == {"synthetic_generated"}
    assert all(s.startswith("synthetic") for s in schema.SOURCES)


def test_manifest_states_no_real_data_and_matches_the_file(synthetic):
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert manifest["real_student_data"] is False and manifest["source"] == "synthetic_generated"
    assert manifest["report_count"] == len(synthetic) and manifest["reports_csv_sha256"] == gen.sha256_file(SYNTHETIC)
    assert manifest["seed"] == gen.SEED and manifest["dataset_version"] == gen.DATASET_VERSION
    assert "do not show real-world performance" in manifest["note"]


def test_no_personal_contact_details_anywhere(pilot, synthetic):
    for r in pilot + synthetic:
        text = " ".join([r["title"], r["description"], r["brand"], r["marks"]])
        assert not validate.EMAIL_LIKE.search(text) and not validate.PHONE_LIKE.search(re.sub(r"[\s\-.]", "", text)), r["report_id"]


# ------------------------------------------------------------------ reproducibility
def test_generator_output_equals_the_committed_file(synthetic):
    assert gen.build_rows() == synthetic


def test_generator_is_deterministic():
    assert gen.build_rows() == gen.build_rows()


def test_a_different_seed_gives_different_data(monkeypatch, synthetic):
    monkeypatch.setattr(gen, "SEED", 7)
    other = gen.build_rows()
    assert other != synthetic and check_eval(other) == []   # still a valid dataset


# ------------------------------------------------------------------ leakage control on the real data
def test_each_confusable_set_and_object_lives_in_one_split(synthetic):
    for column in ("confusable_set", "item_group_id"):
        where = defaultdict(set)
        for r in synthetic:
            where[r[column]].add(r["split"])
        assert all(len(s) == 1 for s in where.values()), column


def test_wording_templates_are_not_shared_between_splits(synthetic):
    where = defaultdict(set)
    for r in synthetic:
        if r["template_id"] != gen.NO_TEMPLATE:
            where[r["template_id"]].add(r["split"])
    assert all(len(s) == 1 for s in where.values())
    for r in synthetic:
        if r["template_id"] != gen.NO_TEMPLATE:
            assert r["template_id"] in gen.TEMPLATE_SPLIT[r["split"]]


def test_split_sizes_follow_the_plan_by_confusable_set(synthetic):
    sets = {split: len({r["confusable_set"] for r in synthetic if r["split"] == split}) for split in schema.EVALUATION_SPLITS}
    total = sum(sets.values())
    assert total == len(gen.CATALOGUE) * gen.SETS_PER_TYPE
    assert abs(sets["train"] / total - 0.6) < 0.02 and abs(sets["validation"] / total - 0.2) < 0.02 and abs(sets["test"] / total - 0.2) < 0.02


# ------------------------------------------------------------------ required composition
def test_every_split_has_every_kind_of_pair_and_report(synthetic):
    for split in schema.EVALUATION_SPLITS:
        stats = validate.pair_stats(synthetic, split)
        for label in ("match", "hard_negative", "easy_negative", "lost_without_match", "found_without_match"):
            assert stats[label] > 0, (split, label)
        kinds = {r["completeness"] for r in synthetic if r["split"] == split}
        assert kinds == set(schema.COMPLETENESS), split


def test_hard_negatives_are_look_alikes_that_differ_only_in_a_distinguishing_mark(synthetic):
    groups = defaultdict(list)
    for r in synthetic:
        groups[r["item_group_id"]].append(r)
    siblings = defaultdict(set)
    for gid, members in groups.items():
        siblings[members[0]["confusable_set"]].add(gid)
    assert all(len(g) >= 2 for g in siblings.values())          # every set has at least two look-alike objects
    for rows in groups.values():
        assert len({r["category"] for r in rows}) == 1


def test_matching_reports_use_different_wording(synthetic):
    groups = defaultdict(lambda: {"lost": [], "found": []})
    for r in synthetic:
        groups[r["item_group_id"]][r["role"]].append(r)
    pairs_checked = different = 0
    for g in groups.values():
        for l in g["lost"]:
            for f in g["found"]:
                pairs_checked += 1
                different += (l["title"] + l["description"]).lower() != (f["title"] + f["description"]).lower()
    assert pairs_checked > 100 and different == pairs_checked       # never an identical lost/found pair


def test_found_date_is_on_or_after_the_lost_date(synthetic):
    groups = defaultdict(lambda: {"lost": [], "found": []})
    for r in synthetic:
        groups[r["item_group_id"]][r["role"]].append(date.fromisoformat(r["event_date"]))
    for g in groups.values():
        for l in g["lost"]:
            for f in g["found"]:
                assert 0 <= (f - l).days <= 4


def test_incomplete_reports_really_are_incomplete(synthetic):
    for r in synthetic:
        if r["completeness"] == "no_description":
            assert r["description"] == ""
        if r["completeness"] == "no_attributes":
            assert not (r["color"] or r["brand"] or r["marks"])
        if r["completeness"] == "short":
            assert 0 < len(r["description"].split()) <= schema.MAX_SHORT_WORDS


def test_no_text_glitches_from_templates(synthetic):
    bad = [r["description"] for r in synthetic
           if re.search(r"\.\.|, \.|,\.|\(\)|,\)|[{}]|  |make\.", r["description"])]
    assert bad == []


def test_no_article_or_plural_mistakes(synthetic):
    """Things like 'an earphones' or 'a Anker' would be artefacts no real student writes."""
    mistakes = []
    for r in synthetic:
        text = r["description"]
        if re.search(r"\b(a|an|this|one) (wired |over-ear )?(earphones|earbuds|headphones|spectacles|glasses|specs)\b", text, re.I):
            mistakes.append(text)
        if re.search(r"\b[Aa] [aeiou]", text) and not re.search(r"\b[Aa] (USB|uni|use|eu)", text, re.I):
            mistakes.append(text)
        if re.search(r"\b[Aa]n [^aeiouAEIOU\s]", text):
            mistakes.append(text)
    assert mistakes == []


def test_plural_and_article_helpers():
    assert gen.is_plural("wired earphones") and gen.is_plural("bunch of keys") and gen.is_plural("spectacles")
    assert not gen.is_plural("key bunch") and not gen.is_plural("bus pass") and not gen.is_plural("calculator")
    assert gen.article("orange") == "an" and gen.article("black") == "a" and gen.article("USB flash drive") == "a"
    pieces = gen.build_pieces(noun="earphones", color="orange", brand="", mark="", loc="Library", when="today")
    assert pieces["an"] == "some" and pieces["a_c"] == "some" and pieces["brand_c"] == "" and pieces["mark_sent"] == ""


def test_validator_rejects_a_too_long_short_description(synthetic):
    rows = mutated(synthetic)
    short = next(r for r in rows if r["completeness"] == "short")
    short["description"] = "one two three four five six seven eight nine"
    assert any("more than 8 words" in p for p in check_eval(rows))


# ------------------------------------------------------------------ the validator must NOTICE problems (negative tests)
def test_validator_detects_a_confusable_set_in_two_splits(synthetic):
    rows = mutated(synthetic)
    target = next(r for r in rows if r["split"] == "train")
    other = next(r for r in rows if r["split"] == "test")
    other["confusable_set"] = target["confusable_set"]
    assert any("LEAK: confusable_set" in p for p in check_eval(rows))


def test_validator_detects_a_template_shared_between_splits(synthetic):
    rows = mutated(synthetic)
    train = next(r for r in rows if r["split"] == "train" and r["template_id"] != gen.NO_TEMPLATE)
    test = next(r for r in rows if r["split"] == "test" and r["template_id"] != gen.NO_TEMPLATE)
    test["template_id"] = train["template_id"]
    assert any("LEAK: wording template" in p for p in check_eval(rows))


def test_validator_detects_identical_text_in_two_splits(synthetic):
    rows = mutated(synthetic)
    a = next(r for r in rows if r["split"] == "train" and r["description"])
    b = next(r for r in rows if r["split"] == "test" and r["description"])
    for column in ("title", "description", "brand", "color", "marks"):
        b[column] = a[column]
    assert any("identical report text appears in several splits" in p for p in check_eval(rows))


def test_validator_detects_a_group_split_across_splits(synthetic):
    rows = mutated(synthetic)
    victim = next(r for r in rows if r["split"] == "train")
    victim["split"] = "test"
    assert any("group" in p and "disagree" in p for p in check_eval(rows))


@pytest.mark.parametrize("column,value,fragment", [
    ("category", "Weapons", "category"), ("location", "The moon", "location"), ("role", "stolen", "role"),
    ("event_date", "31/12/2026", "event_date"), ("source", "real_students", "source"), ("completeness", "perfect", "completeness"),
    ("description", "Call me 9876543210 now", "phone/ID number or email"), ("title", "mail a@b.com", "phone/ID number or email"),
])
def test_validator_rejects_bad_values(synthetic, column, value, fragment):
    rows = mutated(synthetic)
    rows[0][column] = value
    assert any(fragment in p for p in check_eval(rows)), column


def test_validator_rejects_wrong_completeness_labels(synthetic):
    rows = mutated(synthetic)
    complete = next(r for r in rows if r["completeness"] == "complete")
    complete["description"] = ""
    assert any("description is empty" in p for p in check_eval(rows))
    rows = mutated(synthetic)
    empty = next(r for r in rows if r["completeness"] == "no_description")
    empty["description"] = "something"
    assert any("not empty" in p for p in check_eval(rows))
    rows = mutated(synthetic)
    noattr = next(r for r in rows if r["completeness"] == "no_attributes")
    noattr["color"] = "red"
    assert any("no_attributes" in p for p in check_eval(rows))


def test_validator_demands_the_required_composition(synthetic):
    no_hard = [r for r in mutated(synthetic) if not (r["split"] == "test")]
    assert any("missing splits" in p for p in check_eval(no_hard))
    only_matched = [r for r in mutated(synthetic) if r["split"] != "validation" or r["role"] == "lost"]
    assert any("validation" in p for p in check_eval(only_matched))


def test_validator_rejects_dev_rows_in_an_evaluation_file_and_the_reverse(synthetic, pilot):
    rows = mutated(synthetic)
    rows[0]["split"] = "dev"
    assert any("must not contain 'dev'" in p for p in check_eval(rows))
    bad_pilot = mutated(pilot)
    bad_pilot[0]["split"] = "train"
    assert any("pilot file must use split 'dev'" in p for p in validate.check_rows(bad_pilot, expect_eval_splits=False))


def test_validator_rejects_duplicate_ids_and_wrong_columns(synthetic):
    rows = mutated(synthetic)
    rows[1]["report_id"] = rows[0]["report_id"]
    assert any("duplicated" in p for p in check_eval(rows))
    assert validate.check_rows([{"report_id": "x"}], expect_eval_splits=True)[0].startswith("columns are")
    assert validate.check_rows([], expect_eval_splits=True) == ["the file has no rows"]


def test_validator_requires_template_id_for_generated_rows(synthetic):
    rows = mutated(synthetic)
    rows[0]["template_id"] = ""
    assert any("template_id" in p for p in check_eval(rows))


def test_validator_flags_identical_lost_and_found_text():
    base = {c: "" for c in schema.COLUMNS}
    lost = {**base, "report_id": "X1", "role": "lost", "item_group_id": "G1", "confusable_set": "C1", "category": "Other",
            "title": "Umbrella", "description": "Red umbrella.", "location": "Library", "event_date": "2026-09-01",
            "completeness": "complete", "source": "synthetic_handwritten", "split": "dev"}
    found = {**lost, "report_id": "X2", "role": "found"}
    assert any("lost and found text are identical" in p for p in validate.check_rows([lost, found], expect_eval_splits=False))


# ------------------------------------------------------------------ labelled pairs (how the data will be used)
def test_pair_labels():
    a = {"item_group_id": "G1", "confusable_set": "C1"}
    assert pairs.label_pair(a, {"item_group_id": "G1", "confusable_set": "C1"}) == "match"
    assert pairs.label_pair(a, {"item_group_id": "G2", "confusable_set": "C1"}) == "hard_negative"
    assert pairs.label_pair(a, {"item_group_id": "G3", "confusable_set": "C9"}) == "easy_negative"


def test_pairs_never_cross_splits(synthetic):
    split_of = {r["report_id"]: r["split"] for r in synthetic}
    for split in schema.EVALUATION_SPLITS:
        for p in pairs.build_pairs(synthetic, split):
            assert split_of[p["lost_id"]] == split_of[p["found_id"]] == split


def test_pair_counts_equal_the_measured_statistics(synthetic):
    for split in schema.EVALUATION_SPLITS:
        counted = Counter(p["label"] for p in pairs.build_pairs(synthetic, split))
        stats = validate.pair_stats(synthetic, split)
        assert counted["match"] == stats["match"] and counted["hard_negative"] == stats["hard_negative"]
        assert counted["easy_negative"] == stats["easy_negative"]


def test_queries_list_true_matches_and_keep_no_match_cases(synthetic):
    queries = pairs.build_queries(synthetic, "test")
    lost = [r for r in synthetic if r["split"] == "test" and r["role"] == "lost"]
    assert len(queries) == len(lost)
    by_id = {r["report_id"]: r for r in synthetic}
    for q in queries:
        for fid in q["true_matches"]:
            assert by_id[fid]["item_group_id"] == by_id[q["query_id"]]["item_group_id"] and by_id[fid]["role"] == "found"
    assert any(q["true_matches"] == [] for q in queries) and any(q["true_matches"] for q in queries)


def test_stats_file_is_exactly_what_the_validator_measures(synthetic):
    stats = json.loads((schema.DATASET_DIR / "synthetic_v1" / "STATS.json").read_text(encoding="utf-8"))
    assert stats == validate.measure(synthetic)


def test_dataset_card_quotes_the_measured_numbers(synthetic):
    """The card's table was copied from STATS.json; this test stops it drifting away from the data."""
    card = (schema.DATASET_DIR / "README.md").read_text(encoding="utf-8")
    stats = validate.measure(synthetic)
    assert f"{stats['reports']} reports, {stats['item_groups']} objects, {stats['confusable_sets']} confusable sets" in card
    for split, s in stats["by_split"].items():
        p = s["pairs"]
        row = (f"| {split} | {s['reports']} | {s['lost']} | {s['found']} | {s['item_groups']} | {s['confusable_sets']} | {p['match']} | "
               f"{p['hard_negative']} | {p['easy_negative']} | {p['lost_without_match']} | {p['found_without_match']} |")
        assert row in card, split
        c = s["completeness"]
        assert f"{split} {c['complete']} / {c['short']} / {c['no_attributes']} / {c['no_description']}" in card, split


def test_reading_and_writing_round_trips(tmp_path, pilot):
    out = tmp_path / "copy.csv"
    schema.write_rows(out, pilot)
    assert schema.read_rows(out) == pilot


def test_validator_script_runs_end_to_end_and_reports_ok(capsys):
    assert validate.main([]) == 0
    printed = capsys.readouterr().out
    assert printed.count(": OK") == 2 and "PROBLEM" not in printed
