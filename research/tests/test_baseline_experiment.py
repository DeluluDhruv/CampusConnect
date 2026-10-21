"""Tests for the Phase 8 baseline EXPERIMENT: data loading, labels, leakage controls, reproducibility, and the tune/final workflow.

IMPORTANT: nothing here scores the real TEST split. The `final` workflow is exercised only on a throwaway dataset made with a
different random seed, so these tests cannot influence or peek at the real test result.

Run from the project root:   backend/.venv/Scripts/python.exe -m pytest research/tests -q
(needs: pip install -r backend/requirements-ml.txt)
"""
import json
import shutil
from pathlib import Path

import pytest

pytest.importorskip("sklearn")
pd = pytest.importorskip("pandas")
np = pytest.importorskip("numpy")

import generate_synthetic as gen  # noqa: E402
import protocol as P  # noqa: E402
import run  # noqa: E402
import schema  # noqa: E402
import report as R  # noqa: E402
from ml import signals  # noqa: E402
from ml.metrics import choose_threshold  # noqa: E402

DATASET = P.DEFAULT_DATASET
COMMITTED = run.RESULTS_DIR


@pytest.fixture(scope="module")
def df():
    return P.load_dataset(DATASET)


@pytest.fixture(scope="module")
def tuned(tmp_path_factory):
    """tune() on the real dataset into a temporary folder. It never reads a test row, so this is safe."""
    out = tmp_path_factory.mktemp("tuned")
    return run.tune(DATASET, out), out


@pytest.fixture
def mini_dataset(tmp_path, monkeypatch):
    """A different, throwaway dataset (seed 7) for exercising the final-evaluation workflow without touching real test data."""
    monkeypatch.setattr(gen, "SEED", 7)
    path = tmp_path / "other" / "reports.csv"
    schema.write_rows(path, gen.build_rows())
    return path


# ------------------------------------------------------------------ loading and invalid input
def test_dataset_loads_and_empty_descriptions_stay_empty_strings(df):
    assert set(df["split"]) == {"train", "validation", "test"}
    empty = df[df["completeness"] == "no_description"]
    assert len(empty) > 0 and (empty["description"] == "").all()     # NOT NaN: read as text on purpose


def test_missing_file_and_empty_file(tmp_path):
    with pytest.raises(P.DatasetError, match="not found"):
        P.load_dataset(tmp_path / "nope.csv")
    empty = tmp_path / "empty.csv"
    empty.write_text(",".join(schema.COLUMNS) + "\n", encoding="utf-8")
    with pytest.raises(P.DatasetError, match="no rows"):
        P.load_dataset(empty)


def test_missing_required_column(tmp_path, df):
    path = tmp_path / "bad.csv"
    df.drop(columns=["item_group_id"]).to_csv(path, index=False)
    with pytest.raises(P.DatasetError, match="missing required columns"):
        P.load_dataset(path)


def test_unknown_role_and_duplicate_ids(tmp_path, df):
    bad = df.copy()
    bad.loc[0, "role"] = "stolen"
    path = tmp_path / "role.csv"
    bad.to_csv(path, index=False)
    with pytest.raises(P.DatasetError):
        P.load_dataset(path, check_dataset=False)
    dup = df.copy()
    dup.loc[1, "report_id"] = dup.loc[0, "report_id"]
    path2 = tmp_path / "dup.csv"
    dup.to_csv(path2, index=False)
    with pytest.raises(P.DatasetError, match="unique"):
        P.load_dataset(path2, check_dataset=False)


def test_a_dataset_that_fails_the_phase7_validator_is_refused(tmp_path, df):
    leaky = df.copy()
    train_set = leaky.loc[leaky["split"] == "train", "confusable_set"].iloc[0]
    leaky.loc[leaky["split"] == "test", "confusable_set"] = train_set          # a look-alike family now spans two splits
    path = tmp_path / "leaky.csv"
    leaky.to_csv(path, index=False)
    with pytest.raises(P.DatasetError, match="LEAK"):
        P.load_dataset(path)


def test_a_split_without_both_roles_is_refused(df):
    only_lost = df[~((df["split"] == "test") & (df["role"] == "found"))]
    with pytest.raises(P.DatasetError, match="both lost and found"):
        P.split_pool(only_lost, "test")
    with pytest.raises(P.DatasetError, match="no rows"):
        P.split_pool(df, "nonexistent")


# ------------------------------------------------------------------ how pairs and labels are built
def test_pools_stay_inside_their_split_and_roles(df):
    for split in ("train", "validation", "test"):
        lost, found = P.split_pool(df, split)
        assert set(lost["split"]) == set(found["split"]) == {split}
        assert set(lost["role"]) == {"lost"} and set(found["role"]) == {"found"}


def test_label_matrices_agree_with_the_phase7_statistics(df):
    stats = json.loads((schema.DATASET_DIR / "synthetic_v1" / "STATS.json").read_text(encoding="utf-8"))
    for split in ("train", "validation", "test"):
        lost, found = P.split_pool(df, split)
        true, hard = P.truth_matrices(lost, found)
        expected = stats["by_split"][split]["pairs"]
        assert int(true.sum()) == expected["match"] and int(hard.sum()) == expected["hard_negative"]
        assert int(true.size - true.sum() - hard.sum()) == expected["easy_negative"]
        assert not (true & hard).any()                                       # a pair is never both a match and a hard negative


def test_hard_negatives_are_look_alikes_of_a_different_object(df):
    lost, found = P.split_pool(df, "validation")
    true, hard = P.truth_matrices(lost, found)
    for i, j in zip(*np.nonzero(hard)):
        assert lost["confusable_set"][i] == found["confusable_set"][j] and lost["item_group_id"][i] != found["item_group_id"][j]


def test_queries_without_a_true_match_exist_and_are_excluded_from_ranking(df, tuned):
    lost, found = P.split_pool(df, "validation")
    true, _ = P.truth_matrices(lost, found)
    without = int((~true.any(axis=1)).sum())
    r = tuned[0]["validation"]["variants"]["tfidf_text"]["ranking"]
    assert without > 0 and r["queries_without_true_match_excluded"] == without and r["n_queries"] == len(lost) - without


# ------------------------------------------------------------------ the features contain no answers
def test_documents_use_only_title_and_description(df):
    lost, _ = P.split_pool(df, "validation")
    docs = P.documents(lost)
    changed = lost.copy()
    for column in ("category", "location", "event_date", "color", "brand", "marks", "item_group_id", "confusable_set", "template_id",
                   "report_id", "split", "completeness", "source"):
        changed[column] = "SECRET-" + changed[column]
    assert P.documents(changed) == docs                                       # no other column can influence the text


def test_missing_description_gives_a_title_only_document(df):
    row = df[df["completeness"] == "no_description"].iloc[:1].reset_index(drop=True)
    assert P.documents(row)[0] == R.P.build_document(row["title"][0], "") and P.documents(row)[0] != ""


def test_scores_do_not_depend_on_the_answer_columns(df):
    """If shuffling the true labels changes any score, the answer is leaking into the features."""
    sub = df[df["split"].isin(["train", "validation"])].reset_index(drop=True)
    matchers = P.fit_matchers(sub)
    window = P.train_date_window(sub)
    lost, found = P.split_pool(sub, "validation")
    before = P.score_variants(matchers, lost, found, date_window=window, location_weight=0.1)
    rng = np.random.default_rng(0)
    for frame in (lost, found):
        for column in ("item_group_id", "confusable_set", "template_id", "report_id"):
            frame[column] = rng.permutation(frame[column].to_numpy())
    after = P.score_variants(matchers, lost, found, date_window=window, location_weight=0.1)
    assert all((before[k] == after[k]).all() for k in before)


# ------------------------------------------------------------------ leakage controls
def test_the_vectoriser_is_fitted_on_training_text_only(df):
    matchers = P.fit_matchers(df)
    vocab = set(matchers["tfidf"].vocabulary)
    train_words = {w for d in P.documents(df[df["split"] == "train"]) for w in d.split() if len(w) > 1}
    later_words = {w for s in ("validation", "test") for d in P.documents(df[df["split"] == s]) for w in d.split() if len(w) > 1}
    only_later = later_words - train_words
    assert only_later, "expected some words that appear only in validation/test wording"
    assert not (only_later & vocab)                                           # unseen words were NOT learned from later splits
    assert vocab <= train_words


def test_idf_weights_do_not_change_when_other_splits_change(df):
    base = P.fit_matchers(df)["tfidf"]
    altered = df.copy()
    altered.loc[altered["split"] != "train", "description"] = "completely different words zebra quasar"
    again = P.fit_matchers(altered)["tfidf"]
    assert base.vocabulary == again.vocabulary and (base.transform(["blue casio calculator"]) != again.transform(["blue casio calculator"])).nnz == 0


def test_the_date_window_comes_from_training_matches_only(df):
    window = P.train_date_window(df)
    assert (window["min_lag"], window["max_lag"]) == (0, 4) and window["n_training_matches"] > 0
    altered = df.copy()
    altered.loc[altered["split"] != "train", "event_date"] = "2000-01-01"
    assert P.train_date_window(altered) == window


def test_the_date_window_needs_training_matches(df):
    no_matches = df.copy()
    no_matches.loc[no_matches["split"] == "train", "item_group_id"] = ["X%d" % i for i in range((no_matches["split"] == "train").sum())]
    with pytest.raises(P.DatasetError, match="no matching pairs"):
        P.train_date_window(no_matches)


# ------------------------------------------------------------------ tune(): reproducible, validation-only, frozen
def test_tune_is_reproducible(tuned, tmp_path):
    first, out1 = tuned
    second = run.tune(DATASET, tmp_path / "second")
    assert first["config"] == second["config"] and first["validation"] == second["validation"]


def test_tune_reproduces_the_committed_results():
    """The committed frozen_config / validation_results are exactly what tune() produces from the committed dataset."""
    if not (COMMITTED / "frozen_config.json").exists():
        pytest.skip("tune has not been run yet")
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        fresh = run.tune(DATASET, Path(tmp))
        assert fresh["config"] == json.loads((COMMITTED / "frozen_config.json").read_text(encoding="utf-8"))
        assert fresh["validation"] == json.loads((COMMITTED / "validation_results.json").read_text(encoding="utf-8"))


def test_tune_never_reads_test_rows(tuned, tmp_path, df):
    """Garble EVERYTHING in the test rows (text, labels, dates). If tune() used them even slightly, its output would change."""
    garbled = df.copy()
    mask = garbled["split"] == "test"
    for column in ("title", "description", "item_group_id", "confusable_set", "event_date", "category", "location"):
        garbled.loc[mask, column] = "GARBAGE"
    garbled.loc[mask, "event_date"] = "1999-01-01"
    path = tmp_path / "garbled.csv"
    garbled.to_csv(path, index=False)
    result = run.tune(path, tmp_path / "out", check_dataset=False)
    reference = tuned[0]
    drop = lambda c: {k: v for k, v in c.items() if k not in ("dataset",)}
    assert drop(result["config"]) == drop(reference["config"]) and result["validation"] == reference["validation"]


def test_thresholds_are_the_validation_optimum(tuned, df):
    config, _ = tuned[0]["config"], None
    sub = df[df["split"].isin(["train", "validation"])].reset_index(drop=True)
    matchers = P.fit_matchers(sub)
    lost, found = P.split_pool(sub, "validation")
    true, _h = P.truth_matrices(lost, found)
    scores = P.score_variants(matchers, lost, found, date_window=config["date_window"], location_weight=config["location_weight"])
    for variant, tau in config["thresholds"].items():
        assert tau == pytest.approx(choose_threshold(scores[variant].ravel(), true.ravel()))
    assert config["tuned_using_splits"] == ["train", "validation"] and config["fitted_on"] == "train split only"


def test_location_weight_is_chosen_from_validation_only(tuned):
    config = tuned[0]["config"]
    curve = config["location_weight_validation_mrr"]
    best = max(P.LOCATION_WEIGHT_GRID, key=lambda w: (round(curve[str(w)], 12), -w))
    assert config["location_weight"] == best and set(curve) == {str(w) for w in P.LOCATION_WEIGHT_GRID}


def test_validation_results_are_internally_consistent(tuned):
    v = tuned[0]["validation"]
    for name, r in v["variants"].items():
        k = r["ranking"]
        assert 0 <= k["top1_accuracy"] <= k["recall_at_3"] <= 1 and 0 < k["mrr"] <= 1
        lo, hi = k["confidence_95_by_family"]["top1_accuracy"]
        assert lo <= k["top1_accuracy"] <= hi
        t = r["threshold"]
        assert t["tp"] + t["fp"] + t["fn"] + t["tn"] == r["pair_counts"]["pairs"] and t["tp"] + t["fn"] == r["pair_counts"]["true_matches"]
        assert t["false_positives_that_are_hard_negatives"] + t["false_positives_that_are_easy_negatives"] == t["fp"]
        assert sum(r["first_wrong_candidate_kinds"].values()) == k["n_queries"]
        assert r["suggestion_decision"]["correct_suggestions"] <= r["suggestion_decision"]["suggestions_made"]


def test_gates_only_remove_candidates(df):
    sub = df[df["split"].isin(["train", "validation"])].reset_index(drop=True)
    matchers = P.fit_matchers(sub)
    lost, found = P.split_pool(sub, "validation")
    s = P.score_variants(matchers, lost, found, date_window=P.train_date_window(sub), location_weight=0.0)
    text, gated = s["tfidf_text"], s["tfidf_text+category+date"]
    assert ((gated == text) | (gated == signals.GATED)).all()                 # every score is either unchanged or removed


# ------------------------------------------------------------------ final(): evaluated once, only after freezing
def test_final_refuses_without_a_frozen_config(mini_dataset, tmp_path):
    with pytest.raises(run.FinalRunRefused, match="tune"):
        run.final(mini_dataset, tmp_path / "empty")


def test_final_refuses_if_the_dataset_changed_after_tuning(mini_dataset, tmp_path):
    out = tmp_path / "res"
    run.tune(mini_dataset, out)
    modified = tmp_path / "modified.csv"
    shutil.copy(mini_dataset, modified)
    with open(modified, "a", encoding="utf-8") as f:
        f.write("\n")
    with pytest.raises(run.FinalRunRefused, match="dataset changed"):
        run.final(modified, out)


def test_final_runs_once_and_refuses_a_second_look(mini_dataset, tmp_path):
    out = tmp_path / "res"
    run.tune(mini_dataset, out)
    test = run.final(mini_dataset, out)
    assert test["split"] == "test" and test["rerun_of_an_earlier_test_evaluation"] is False
    assert (out / "test_results.json").exists() and (out / "RESULTS.md").exists() and (out / "latency.json").exists()
    with pytest.raises(run.FinalRunRefused, match="already evaluated"):
        run.final(mini_dataset, out)


def test_a_forced_rerun_is_recorded_and_keeps_the_first_result(mini_dataset, tmp_path):
    out = tmp_path / "res"
    run.tune(mini_dataset, out)
    first = run.final(mini_dataset, out)
    second = run.final(mini_dataset, out, rerun=True)
    assert second["rerun_of_an_earlier_test_evaluation"] is True
    assert json.loads((out / "test_results.previous.json").read_text(encoding="utf-8")) == first


def test_final_uses_the_frozen_settings_not_new_choices(mini_dataset, tmp_path):
    out = tmp_path / "res"
    tuned_result = run.tune(mini_dataset, out)
    test = run.final(mini_dataset, out)
    for name, r in test["variants"].items():
        assert r["threshold"]["tau"] == tuned_result["config"]["thresholds"][name]


def test_committed_test_results_cannot_be_overwritten_by_accident():
    if not (COMMITTED / "test_results.json").exists():
        pytest.skip("the final evaluation has not been run yet")
    with pytest.raises(run.FinalRunRefused, match="already evaluated"):
        run.final(DATASET, COMMITTED)                                         # refuses BEFORE reading any data
    committed = json.loads((COMMITTED / "test_results.json").read_text(encoding="utf-8"))
    assert committed["rerun_of_an_earlier_test_evaluation"] is False


# ------------------------------------------------------------------ examples report
def test_examples_follow_a_fixed_rule_and_say_scores_are_not_probabilities(df):
    sub = df[df["split"].isin(["train", "validation"])].reset_index(drop=True)
    matchers = P.fit_matchers(sub)
    window = P.train_date_window(sub)
    text = R.build_examples(sub, "validation", matchers, date_window=window, location_weight=0.0)
    again = R.build_examples(sub, "validation", matchers, date_window=window, location_weight=0.0)
    assert text == again and "not probabilities" in text and "Selection rule" in text
    for heading in ("Correctly ranked", "Look-alikes that fooled the matcher", "Missed"):
        assert heading in text
    assert "TRUE MATCH" in text and "hard negative (look-alike)" in text and "words that raised the score" in text


def test_results_markdown_warns_about_synthetic_data(tuned):
    cfg, val = tuned[0]["config"], tuned[0]["validation"]
    md = R.build_results_md(config=cfg, validation=val, test=None, examples={}, latency=None)
    assert "SYNTHETIC" in md and "do not show how the system would perform on real campus reports" in md and "not probabilities" in md


# ------------------------------------------------------------------ documentation must match the committed results
def test_the_research_plan_quotes_the_committed_results_exactly():
    """Every ranking row in docs/RESEARCH_PLAN.md section 9 must equal what the result files say (no hand-typed numbers)."""
    if not (COMMITTED / "test_results.json").exists():
        pytest.skip("the final evaluation has not been run yet")
    plan = (Path(__file__).resolve().parents[2] / "docs" / "RESEARCH_PLAN.md").read_text(encoding="utf-8")
    labels = {"keyword_overlap": "B0 keyword overlap", "tfidf_text": "B1 TF-IDF + cosine (text only)", "tfidf_text+category": "B1 + category gate",
              "tfidf_text+category+date": "B1 + category + date window", "tfidf_text+category+date+location": "B1 + category + date + location bonus"}
    for file in ("validation_results.json", "test_results.json"):
        result = json.loads((COMMITTED / file).read_text(encoding="utf-8"))
        for variant, name in labels.items():
            k = result["variants"][variant]["ranking"]
            lo, hi = k["confidence_95_by_family"]["top1_accuracy"]
            row = (f"| {name} | {k['n_queries']} | {100 * k['top1_accuracy']:.1f}% | {100 * k['recall_at_3']:.1f}% | {k['mrr']:.3f} | "
                   f"{100 * lo:.1f}% to {100 * hi:.1f}% |")
            assert row in plan, (file, variant)


def test_results_report_contains_the_synthetic_warning_and_both_splits():
    if not (COMMITTED / "RESULTS.md").exists():
        pytest.skip("the final evaluation has not been run yet")
    md = (COMMITTED / "RESULTS.md").read_text(encoding="utf-8")
    assert "SYNTHETIC" in md and "Validation split" in md and "Test split (final, evaluated once)" in md and "not probabilities" in md
    assert "Correctly ranked" in md and "Look-alikes that fooled the matcher" in md and "Missed" in md
