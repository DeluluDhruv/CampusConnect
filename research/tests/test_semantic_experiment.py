"""Tests for the Phase 9 comparison: fairness against Phase 8, pre-registered rules, leakage control, reproducibility, guards.

TWO KINDS OF TEST, clearly separated:
  * MOCKED model tests (the FakeModel below): fast, offline, prove OUR protocol code. They say nothing about the real model.
  * REAL model tests (marked in their names/docstrings with REAL): load the actual pretrained model from the local cache and
    are skipped automatically if the optional packages or the cached model are missing.

NOTHING here scores the real TEST split with `final` except through a throwaway dataset (seed 7), so these tests cannot peek at the
real test result. Run from the project root:  backend/.venv/Scripts/python.exe -m pytest research/tests -q
"""
import hashlib
import json
import shutil
from pathlib import Path

import pytest

pytest.importorskip("sklearn")
np = pytest.importorskip("numpy")
pytest.importorskip("pandas")

import generate_synthetic as gen  # noqa: E402
import run as baseline_run  # noqa: E402  (Phase 8 runner)
import schema  # noqa: E402
import semantic_protocol as S  # noqa: E402
import semantic_report as SR  # noqa: E402
import semantic_run as sem_run  # noqa: E402
from ml.semantic import EMBEDDING_DIM, MODEL_REVISION, ModelUnavailable, SentenceEmbeddingMatcher  # noqa: E402
from ml.signals import GATED  # noqa: E402

P = S.P
DATASET = P.DEFAULT_DATASET
COMMITTED = sem_run.RESULTS_DIR
PHASE8 = sem_run.PHASE8_RESULTS


class FakeModel:
    """MOCK: a word-hash embedding (shared words -> similar vectors) that also records every text it is asked to encode."""

    def __init__(self):
        self.seen: list[str] = []

    def encode(self, texts, batch_size, convert_to_numpy, normalize_embeddings, show_progress_bar):
        self.seen.extend(texts)
        rows = []
        for t in texts:
            v = np.zeros(EMBEDDING_DIM)
            for w in t.lower().replace(".", " ").replace(",", " ").split():
                v += np.random.default_rng(int(hashlib.sha256(w.encode()).hexdigest()[:8], 16)).normal(size=EMBEDDING_DIM)
            rows.append(v / np.linalg.norm(v) if np.linalg.norm(v) else v)
        return np.asarray(rows, dtype=np.float32)


def mock_factory(model=None):
    model = model or FakeModel()
    return lambda: SentenceEmbeddingMatcher(model_factory=lambda *a: model), model


@pytest.fixture(scope="module")
def df():
    return P.load_dataset(DATASET)


@pytest.fixture(scope="module")
def mock_tuned(tmp_path_factory):
    """tune() on the real dataset with a MOCK model. Reading only train + validation, so it is safe."""
    factory, model = mock_factory()
    out = tmp_path_factory.mktemp("mock_tuned")
    return sem_run.tune(DATASET, out, semantic_factory=factory), model, out


@pytest.fixture
def mini(tmp_path, monkeypatch):
    """A throwaway dataset (seed 7) with its OWN Phase 8 results, to exercise final() without touching the real test split."""
    monkeypatch.setattr(gen, "SEED", 7)
    path = tmp_path / "other" / "reports.csv"
    schema.write_rows(path, gen.build_rows())
    base = tmp_path / "base"
    baseline_run.tune(path, base)
    baseline_run.final(path, base)
    return path, base


# ------------------------------------------------------------------ fairness: identical to Phase 8
def test_tfidf_rows_reproduce_phase8_exactly_on_validation(mock_tuned):
    """The strongest compatibility test: our T1/T2 results are IDENTICAL to the committed Phase 8 validation results."""
    result = mock_tuned[0]["validation"]
    phase8 = json.loads((PHASE8 / "validation_results.json").read_text(encoding="utf-8"))
    strip = lambda d: {k: v for k, v in d.items() if k != "variant"}  # noqa: E731
    for ours, theirs in S.PHASE8_NAMES.items():
        assert strip(result["variants"][ours]) == strip(phase8["variants"][theirs])
    assert (result["n_queries"], result["n_candidates"]) == (phase8["n_queries"], phase8["n_candidates"])


def test_all_variants_share_the_same_queries_candidates_and_pairs(mock_tuned):
    variants = mock_tuned[0]["validation"]["variants"]
    assert len({json.dumps(v["pair_counts"], sort_keys=True) for v in variants.values()}) == 1
    assert len({v["ranking"]["n_queries"] for v in variants.values()}) == 1
    assert len({v["ranking"]["queries_without_true_match_excluded"] for v in variants.values()}) == 1


def test_compatibility_check_detects_a_difference(mock_tuned):
    result = json.loads(json.dumps(mock_tuned[0]["validation"]))
    phase8 = json.loads((PHASE8 / "validation_results.json").read_text(encoding="utf-8"))
    sem_run.check_matches_phase8(result, phase8)                                   # identical: passes
    result["variants"]["tfidf_text"]["ranking"]["mrr"] += 0.01
    with pytest.raises(sem_run.CompatibilityError, match="like for like"):
        sem_run.check_matches_phase8(result, phase8)
    result["variants"]["tfidf_text"]["ranking"]["mrr"] -= 0.01
    result["n_queries"] += 1
    with pytest.raises(sem_run.CompatibilityError, match="counts"):
        sem_run.check_matches_phase8(result, phase8)


def test_the_same_metric_code_is_used_for_both_methods():
    assert S.P.evaluate_variant.__module__ == "protocol" and S.P.query_ranks.__module__ == "protocol"
    assert S.P.pessimistic_rank.__module__ == "ml.metrics"


# ------------------------------------------------------------------ the pre-registered decision rules
def _matrix_where_first_is_right(first_right: list[bool]):
    """Scores for len(first_right) queries x 2 candidates; candidate 0 is the true match. True -> it scores first."""
    scores = np.array([[0.9, 0.1] if ok else [0.1, 0.9] for ok in first_right])
    true = np.array([[True, False]] * len(first_right))
    return scores, true


def test_complementarity_counts_and_the_sound_basis_rule():
    t, true = _matrix_where_first_is_right([True, True, False, False, False])
    s, _ = _matrix_where_first_is_right([False, False, True, True, True])
    c = S.complementarity(t, s, true)
    assert (c["semantic_right_tfidf_wrong"], c["tfidf_right_semantic_wrong"], c["both_right"], c["both_wrong"]) == (3, 2, 0, 0)
    assert c["hybrid_justified"] is True
    t2, _ = _matrix_where_first_is_right([True, False, False, False, False])           # TF-IDF fixes only 1 of the embedding's mistakes
    s2, _ = _matrix_where_first_is_right([False, True, True, True, True])
    assert S.complementarity(t2, s2, true)["hybrid_justified"] is False


def test_complementarity_ignores_queries_without_a_true_match():
    scores = np.array([[0.9, 0.1], [0.5, 0.4]])
    true = np.array([[True, False], [False, False]])
    assert S.complementarity(scores, scores, true)["n_queries_with_match"] == 1


def test_the_hybrid_is_not_built_when_the_rule_fails_and_nothing_hybrid_is_reported(mock_tuned):
    cfg, val = mock_tuned[0]["config"], mock_tuned[0]["validation"]
    comp = cfg["complementarity_on_validation"]
    assert cfg["hybrid_built"] == comp["hybrid_justified"]
    assert ("hybrid_text" in val["variants"]) == cfg["hybrid_built"] and ("hybrid_gated" in val["variants"]) == cfg["hybrid_built"]
    if not cfg["hybrid_built"]:
        assert cfg["hybrid_weight"] is None and cfg["hybrid_weight_validation_mrr"] is None


def test_hybrid_weight_endpoints_equal_the_pure_methods():
    a, b = np.array([[0.2, 0.8]]), np.array([[0.6, 0.1]])
    assert (S.combine_hybrid(a, b, 0.0) == a).all() and (S.combine_hybrid(a, b, 1.0) == b).all()
    assert S.combine_hybrid(a, b, 0.5).tolist() == [[pytest.approx(0.4), pytest.approx(0.45)]]
    for bad in (-0.1, 1.1):
        with pytest.raises(ValueError):
            S.combine_hybrid(a, b, bad)


def test_hybrid_weight_choice_uses_validation_mrr_and_prefers_the_smaller_weight_on_ties():
    tfidf = np.array([[0.9, 0.1], [0.9, 0.1]])
    semantic = np.array([[0.9, 0.1], [0.9, 0.1]])
    true = np.array([[True, False], [True, False]])
    weight, curve = S.choose_hybrid_weight(tfidf, semantic, true)
    assert weight == 0.0 and set(curve) == {str(w) for w in S.HYBRID_WEIGHT_GRID} and len(set(curve.values())) == 1     # all equal: smallest wins
    semantic_better = np.array([[0.1, 0.9], [0.1, 0.9]])
    tfidf_wrong = np.array([[0.1, 0.9], [0.1, 0.9]])
    w2, _ = S.choose_hybrid_weight(tfidf_wrong, np.array([[0.9, 0.1], [0.9, 0.1]]), true)
    assert w2 >= 0.6          # semantic is right and TF-IDF is wrong: a mostly-semantic mix wins


# ------------------------------------------------------------------ variants and gates
def test_gated_variants_only_remove_candidates_and_stay_below_every_real_score(mock_tuned, df):
    sub = df[df["split"].isin(["train", "validation"])].reset_index(drop=True)
    matchers = P.fit_matchers(sub)
    semantic = SentenceEmbeddingMatcher(model_factory=lambda *a: FakeModel())
    lost, found = P.split_pool(sub, "validation")
    texts = S.text_scores(matchers, semantic, lost, found)
    scores = S.variant_scores(texts, lost, found, date_window=P.train_date_window(sub), hybrid_weight=None)
    assert set(scores) == {"tfidf_text", "semantic_text", "tfidf_gated", "semantic_gated"}
    for text, gated in (("tfidf_text", "tfidf_gated"), ("semantic_text", "semantic_gated")):
        assert ((scores[gated] == scores[text]) | (scores[gated] == GATED)).all()
    assert scores["semantic_text"].min() > GATED


def test_hybrid_variants_exist_only_when_a_weight_is_given(df):
    sub = df[df["split"].isin(["train", "validation"])].reset_index(drop=True)
    matchers, semantic = P.fit_matchers(sub), SentenceEmbeddingMatcher(model_factory=lambda *a: FakeModel())
    lost, found = P.split_pool(sub, "validation")
    texts = S.text_scores(matchers, semantic, lost, found)
    with_hybrid = S.variant_scores(texts, lost, found, date_window=P.train_date_window(sub), hybrid_weight=0.5)
    assert {"hybrid_text", "hybrid_gated"} <= set(with_hybrid) and S.active_variants(0.5) == tuple(S.active_variants(0.5))
    assert S.active_variants(None) == ("tfidf_text", "semantic_text", "tfidf_gated", "semantic_gated")


# ------------------------------------------------------------------ leakage control
def test_embedding_text_uses_only_title_and_description(df):
    lost, _ = P.split_pool(df, "validation")
    base = S.embedding_texts(lost)
    changed = lost.copy()
    for column in ("category", "location", "event_date", "color", "brand", "marks", "item_group_id", "confusable_set", "template_id", "report_id", "split"):
        changed[column] = "SECRET-" + changed[column]
    assert S.embedding_texts(changed) == base


def test_semantic_scores_do_not_depend_on_the_answer_columns(df):
    sub = df[df["split"].isin(["train", "validation"])].reset_index(drop=True)
    matchers, semantic = P.fit_matchers(sub), SentenceEmbeddingMatcher(model_factory=lambda *a: FakeModel())
    lost, found = P.split_pool(sub, "validation")
    before = S.text_scores(matchers, semantic, lost, found)
    rng = np.random.default_rng(0)
    for frame in (lost, found):
        for column in ("item_group_id", "confusable_set", "template_id", "report_id"):
            frame[column] = rng.permutation(frame[column].to_numpy())
    after = S.text_scores(matchers, semantic, lost, found)
    assert (before["tfidf"] == after["tfidf"]).all() and (before["semantic"] == after["semantic"]).all()


def test_tune_never_sends_a_test_report_to_the_model_and_ignores_test_content(mock_tuned, tmp_path, df):
    """Mark every test row's text with a unique token. If tune() encoded or used any test row, the token (or a changed result) would show."""
    garbled = df.copy()
    mask = garbled["split"] == "test"
    garbled.loc[mask, "title"] = "TESTROWMARKER " + garbled.loc[mask, "title"]
    garbled.loc[mask, "item_group_id"] = "GARBAGE"
    garbled.loc[mask, "event_date"] = "1999-01-01"
    path = tmp_path / "garbled.csv"
    garbled.to_csv(path, index=False)
    factory, model = mock_factory()
    result = sem_run.tune(path, tmp_path / "out", semantic_factory=factory, check_dataset=False)
    assert model.seen and not any("TESTROWMARKER" in t for t in model.seen)
    drop = lambda c: {k: v for k, v in c.items() if k not in ("dataset", "semantic_model")}  # noqa: E731
    assert drop(result["config"]) == drop(mock_tuned[0]["config"]) and result["validation"] == mock_tuned[0]["validation"]


def test_tune_encodes_only_validation_reports(mock_tuned, df):
    _, model, _ = mock_tuned
    validation_texts = set(S.embedding_texts(df[df["split"] == "validation"]))
    other_texts = set(S.embedding_texts(df[df["split"].isin(["train", "test"])])) - validation_texts
    assert set(model.seen) <= validation_texts and not (set(model.seen) & other_texts)


def test_no_training_happens_the_model_is_pretrained_and_pinned(mock_tuned):
    m = mock_tuned[0]["config"]["semantic_model"]
    assert m["pretrained_only"] is True and m["trained_or_fine_tuned_here"] is False and m["revision"] == MODEL_REVISION
    assert mock_tuned[0]["config"]["tuned_using_splits"] == ["train", "validation"]


def test_thresholds_are_chosen_on_validation_pairs(mock_tuned, df):
    from ml.metrics import choose_threshold
    cfg = mock_tuned[0]["config"]
    sub = df[df["split"].isin(["train", "validation"])].reset_index(drop=True)
    matchers, semantic = P.fit_matchers(sub), SentenceEmbeddingMatcher(model_factory=lambda *a: FakeModel())
    lost, found = P.split_pool(sub, "validation")
    true, _h = P.truth_matrices(lost, found)
    scores = S.variant_scores(S.text_scores(matchers, semantic, lost, found), lost, found, date_window=cfg["date_window"], hybrid_weight=cfg["hybrid_weight"])
    for variant, tau in cfg["thresholds"].items():
        assert tau == pytest.approx(choose_threshold(scores[variant].ravel(), true.ravel()))


# ------------------------------------------------------------------ reproducibility
def test_tune_with_the_mock_model_is_reproducible(mock_tuned, tmp_path):
    factory, _ = mock_factory()
    again = sem_run.tune(DATASET, tmp_path / "again", semantic_factory=factory)
    assert again["config"] == mock_tuned[0]["config"] and again["validation"] == mock_tuned[0]["validation"]


def _real_semantic_or_skip():
    pytest.importorskip("sentence_transformers")
    matcher = S.make_semantic(local_files_only=True)
    try:
        matcher.load()
    except ModelUnavailable as exc:
        pytest.skip(f"REAL model not cached: {exc}")
    return lambda: S.make_semantic(local_files_only=True)


def test_REAL_model_tune_reproduces_the_committed_validation_results(tmp_path):
    """REAL pretrained model: re-running tune on this machine gives exactly the committed frozen config and validation results."""
    if not (COMMITTED / "frozen_config.json").exists():
        pytest.skip("tune has not been run yet")
    factory = _real_semantic_or_skip()
    fresh = sem_run.tune(DATASET, tmp_path / "fresh", semantic_factory=factory)
    committed_cfg = json.loads((COMMITTED / "frozen_config.json").read_text(encoding="utf-8"))
    assert fresh["config"] == committed_cfg
    assert fresh["validation"] == json.loads((COMMITTED / "validation_results.json").read_text(encoding="utf-8"))


def test_REAL_model_gives_a_paraphrase_a_higher_score_than_an_unrelated_text():
    factory = _real_semantic_or_skip()
    s = factory().similarity(["dark wallet with a silver emblem"], ["black leather purse with a metallic logo", "red folding umbrella"])
    assert s[0, 0] > s[0, 1] + 0.2


# ------------------------------------------------------------------ final(): once, frozen, compatible
def _tuned_mini(mini, tmp_path):
    path, base = mini
    factory, model = mock_factory()
    out = tmp_path / "res"
    tuned = sem_run.tune(path, out, baseline_dir=base, semantic_factory=factory)
    return path, base, out, factory, tuned


def test_final_refuses_without_a_frozen_config_or_after_the_dataset_changed(mini, tmp_path):
    path, base = mini
    with pytest.raises(sem_run.FinalRunRefused, match="tune"):
        sem_run.final(path, tmp_path / "none", baseline_dir=base)
    path, base, out, factory, _ = _tuned_mini(mini, tmp_path)
    modified = tmp_path / "modified.csv"
    shutil.copy(path, modified)
    with open(modified, "a", encoding="utf-8") as f:
        f.write("\n")
    with pytest.raises(sem_run.FinalRunRefused, match="dataset changed"):
        sem_run.final(modified, out, baseline_dir=base, semantic_factory=factory)


def test_final_runs_once_matches_phase8_and_refuses_a_second_look(mini, tmp_path):
    path, base, out, factory, tuned = _tuned_mini(mini, tmp_path)
    test = sem_run.final(path, out, baseline_dir=base, semantic_factory=factory)
    assert test["split"] == "test" and test["rerun_of_an_earlier_test_evaluation"] is False
    for f in ("test_results.json", "resources.json", "RESULTS.md"):
        assert (out / f).exists()
    for name, r in test["variants"].items():
        assert r["threshold"]["tau"] == tuned["config"]["thresholds"][name]                       # frozen thresholds, no new choices
    with pytest.raises(sem_run.FinalRunRefused, match="already evaluated"):
        sem_run.final(path, out, baseline_dir=base, semantic_factory=factory)


def test_a_forced_rerun_is_recorded_and_keeps_the_first_result(mini, tmp_path):
    path, base, out, factory, _ = _tuned_mini(mini, tmp_path)
    first = sem_run.final(path, out, baseline_dir=base, semantic_factory=factory)
    second = sem_run.final(path, out, baseline_dir=base, semantic_factory=factory, rerun=True)
    assert second["rerun_of_an_earlier_test_evaluation"] is True
    assert json.loads((out / "test_results.previous.json").read_text(encoding="utf-8")) == first


def test_final_stops_and_writes_nothing_if_tfidf_differs_from_phase8(mini, tmp_path):
    path, base, out, factory, _ = _tuned_mini(mini, tmp_path)
    tampered = json.loads((base / "test_results.json").read_text(encoding="utf-8"))
    tampered["variants"]["tfidf_text"]["ranking"]["mrr"] += 0.05
    (base / "test_results.json").write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(sem_run.CompatibilityError):
        sem_run.final(path, out, baseline_dir=base, semantic_factory=factory)
    assert not (out / "test_results.json").exists()                                                # the one-time test run was NOT consumed


def test_committed_test_results_cannot_be_overwritten_by_accident():
    if not (COMMITTED / "test_results.json").exists():
        pytest.skip("the final comparison has not been run yet")
    with pytest.raises(sem_run.FinalRunRefused, match="already evaluated"):
        sem_run.final(DATASET, COMMITTED)                                                          # refuses BEFORE reading any data
    assert json.loads((COMMITTED / "test_results.json").read_text(encoding="utf-8"))["rerun_of_an_earlier_test_evaluation"] is False


# ------------------------------------------------------------------ resources and report
def test_resource_measurement_reports_cost_next_to_tfidf(df):
    factory, _ = mock_factory()
    matchers = P.fit_matchers(df)
    r = S.measure_resources(df, "validation", matchers, factory, repeats=2)
    assert r["device"] == "cpu" and r["per_query_ms"]["median_ms"] >= 0 and r["encode_all_reports"]["reports"] == len(df)
    assert "median_ms" in r["tfidf_per_query_ms_for_comparison"] and "model_cache_megabytes" in r


def test_report_builds_with_warnings_and_without_a_hybrid(mock_tuned, df):
    cfg, val = mock_tuned[0]["config"], mock_tuned[0]["validation"]
    matchers = P.fit_matchers(df)
    sem = SentenceEmbeddingMatcher(model_factory=lambda *a: FakeModel())
    sections = {"probes": SR.probes_table(matchers, sem), "examples_validation": SR.examples(df, "validation", matchers, sem, cfg["date_window"], cfg["hybrid_weight"]),
                "examples_test": "(skipped)"}
    resources = {"model_load_seconds_from_cache": 1, "encode_all_reports": {"reports": 3, "seconds": 1, "reports_per_second": 3},
                 "per_query_ms": {"pool_size": 3, "median_ms": 1, "p95_ms": 2}, "tfidf_per_query_ms_for_comparison": {"median_ms": 0.4, "p95_ms": 0.7},
                 "model_cache_megabytes": 91.6, "peak_process_memory_mb_whole_run": 1000.0, "note": "n"}
    md = SR.build_results_md(config=cfg, validation=val, test=val, resources=resources, sections=sections)
    assert "SYNTHETIC" in md and "not probabilities" in md and "do not show how the system would perform on real campus reports" in md
    assert "Where the embedding model helps" in md and "Where TF-IDF does better" in md and "Where both fail" in md and "Illustration (not an evaluation)" in md
    assert ("Hybrid not built" in md) == (not cfg["hybrid_built"]) and "not trained or fine-tuned here" in md


def test_the_probe_sentences_are_documented_as_not_part_of_the_evaluation():
    assert len(SR.PROBES) >= 4 and {kind.split(" ")[0] for _, _, kind in SR.PROBES} == {"paraphrase", "unrelated"}


# ------------------------------------------------------------------ documentation must match the committed results
def test_the_research_plan_quotes_the_committed_phase9_tables_exactly():
    """The ranking, paired and pair-decision tables in RESEARCH_PLAN.md section 10 are generated from the result files."""
    if not (COMMITTED / "test_results.json").exists():
        pytest.skip("the final comparison has not been run yet")
    plan = (Path(__file__).resolve().parents[2] / "docs" / "RESEARCH_PLAN.md").read_text(encoding="utf-8")
    section = plan[plan.index("## 10. Phase 9"):]
    val = json.loads((COMMITTED / "validation_results.json").read_text(encoding="utf-8"))
    test = json.loads((COMMITTED / "test_results.json").read_text(encoding="utf-8"))
    for result in (val, test):
        assert SR.ranking_table(result) in section
    assert SR.paired_table(test) in section and SR.threshold_table(test) in section


def test_committed_phase9_results_follow_the_pre_registered_rules():
    if not (COMMITTED / "test_results.json").exists():
        pytest.skip("the final comparison has not been run yet")
    cfg = json.loads((COMMITTED / "frozen_config.json").read_text(encoding="utf-8"))
    test = json.loads((COMMITTED / "test_results.json").read_text(encoding="utf-8"))
    comp = cfg["complementarity_on_validation"]
    assert comp["hybrid_justified"] == (comp["semantic_right_tfidf_wrong"] >= 2 and comp["tfidf_right_semantic_wrong"] >= 2) == cfg["hybrid_built"]
    assert ("hybrid_text" in test["variants"]) == cfg["hybrid_built"]
    for name, c in test["paired_mrr_comparisons"].items():
        assert c["clear_difference"] == (c["interval"][0] > 0 or c["interval"][1] < 0)       # the decision rule is applied mechanically
    assert cfg["semantic_model"]["revision"] == MODEL_REVISION and cfg["tuned_using_splits"] == ["train", "validation"]
    plan = (Path(__file__).resolve().parents[2] / "docs" / "RESEARCH_PLAN.md").read_text(encoding="utf-8")
    assert plan.index("## 10. Phase 9") < plan.index("### 10.5 Results")             # the design was written before the results section
