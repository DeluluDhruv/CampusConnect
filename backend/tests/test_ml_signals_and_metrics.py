"""Unit tests for the structured signals and the evaluation metrics, with values worked out by hand."""
import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")

from ml import signals  # noqa: E402
from ml.metrics import (  # noqa: E402
    GATED, choose_threshold, classification_report_text, cluster_bootstrap_ci, per_query_values, pessimistic_rank, ranking_summary,
    suggestion_metrics, threshold_metrics,
)


# ---------------- signals ----------------
def test_category_gate():
    g = signals.category_gate(["Keys", "Other"], ["Other", "Keys", "Keys"])
    assert g.tolist() == [[False, True, True], [True, False, False]]


def test_date_gate_window():
    q, c = ["2026-09-01"], ["2026-08-31", "2026-09-01", "2026-09-05", "2026-09-06"]
    assert signals.date_gate(q, c, min_lag=0, max_lag=4).tolist() == [[False, True, True, False]]   # before / same day / +4 / +5
    assert signals.date_lag_days("2026-09-01", "2026-09-04") == 3 and signals.date_lag_days("2026-09-04", "2026-09-01") == -3


def test_date_gate_validation():
    with pytest.raises(ValueError):
        signals.date_gate(["2026-09-01"], ["2026-09-02"], min_lag=5, max_lag=1)
    with pytest.raises(ValueError):
        signals.date_gate(["not-a-date"], ["2026-09-02"], min_lag=0, max_lag=1)


def test_location_match():
    assert signals.location_match(["Library"], ["Library", "Canteen"]).tolist() == [[True, False]]


def test_combine_applies_bonus_and_gates():
    text = np.array([[0.5, 0.4, 0.3]])
    same = np.array([[False, True, False]])
    gate = np.array([[True, True, False]])
    out = signals.combine(text, gates=[gate], same_location=same, location_weight=0.2)
    assert out.tolist() == [[0.5, pytest.approx(0.6), GATED]]
    assert signals.combine(text).tolist() == text.tolist()          # no signals: text scores unchanged
    assert text.tolist() == [[0.5, 0.4, 0.3]]                       # input not modified


def test_combine_validation():
    with pytest.raises(ValueError):
        signals.combine(np.zeros((1, 2)), gates=[np.ones((2, 1), dtype=bool)])
    with pytest.raises(ValueError):
        signals.combine(np.zeros((1, 2)), same_location=np.ones((1, 2), dtype=bool), location_weight=-0.1)


# ---------------- ranking metrics ----------------
def test_pessimistic_rank_basic_and_ties():
    s = np.array([0.9, 0.5, 0.7, 0.1])
    assert pessimistic_rank(s, np.array([0, 0, 1, 0], dtype=bool)) == 2                    # only 0.9 beats 0.7
    assert pessimistic_rank(s, np.array([1, 0, 0, 0], dtype=bool)) == 1
    tie = np.array([0.5, 0.5, 0.5])
    assert pessimistic_rank(tie, np.array([1, 0, 0], dtype=bool)) == 3                     # ties count AGAINST the matcher
    assert pessimistic_rank(tie, np.array([1, 1, 0], dtype=bool)) == 2                     # a second true match is not an obstacle
    assert pessimistic_rank(np.zeros(3), np.array([0, 1, 0], dtype=bool)) == 3             # all-zero scores: worst case rank


def test_pessimistic_rank_ignores_list_order():
    truth = np.array([1, 0, 0, 0], dtype=bool)
    scores = np.array([0.3, 0.3, 0.3, 0.3])
    assert pessimistic_rank(scores, truth) == pessimistic_rank(scores[::-1], truth[::-1]) == 4


def test_pessimistic_rank_with_best_of_several_true_matches():
    s = np.array([0.2, 0.9, 0.6])
    assert pessimistic_rank(s, np.array([1, 1, 0], dtype=bool)) == 1                        # best true match is 0.9


def test_pessimistic_rank_none_without_a_true_match_and_validation():
    assert pessimistic_rank(np.array([0.1, 0.2]), np.array([False, False])) is None
    with pytest.raises(ValueError):
        pessimistic_rank(np.array([0.1]), np.array([True, False]))


def test_ranking_summary_hand_computed():
    out = ranking_summary([1, 2, 4, 1])
    assert out == {"n_queries": 4, "top1_accuracy": 0.5, "recall_at_3": 0.75, "mrr": pytest.approx((1 + 0.5 + 0.25 + 1) / 4)}


def test_ranking_summary_validation():
    with pytest.raises(ValueError, match="undefined"):
        ranking_summary([])
    with pytest.raises(ValueError, match="start at 1"):
        ranking_summary([0, 1])


def test_per_query_values_average_to_the_summary():
    ranks = [1, 3, 5, 2]
    v, s = per_query_values(ranks), ranking_summary(ranks)
    assert v["top1_accuracy"].mean() == s["top1_accuracy"] and v["recall_at_3"].mean() == s["recall_at_3"] and v["mrr"].mean() == pytest.approx(s["mrr"])


# ---------------- bootstrap ----------------
def test_cluster_bootstrap_is_reproducible_and_seed_dependent():
    values = {"mrr": np.array([1.0, 0.5, 0.25, 1.0, 0.1, 0.5])}
    clusters = ["a", "a", "b", "b", "c", "c"]
    one = cluster_bootstrap_ci(values, clusters, n_boot=300, seed=1)
    assert one == cluster_bootstrap_ci(values, clusters, n_boot=300, seed=1)
    assert one != cluster_bootstrap_ci(values, clusters, n_boot=300, seed=2)
    lo, hi = one["mrr"]
    assert 0.1 <= lo <= values["mrr"].mean() <= hi <= 1.0


def test_cluster_bootstrap_resamples_whole_families():
    # Two families with opposite results: every resample is a mix of whole families, so the mean can only be 0, .5 or 1.
    values = {"hit": np.array([1.0, 1.0, 0.0, 0.0])}
    lo, hi = cluster_bootstrap_ci(values, ["x", "x", "y", "y"], n_boot=200, seed=3)["hit"]
    assert (lo, hi) == (0.0, 1.0)


def test_cluster_bootstrap_validation():
    with pytest.raises(ValueError):
        cluster_bootstrap_ci({"a": np.array([1.0, 0.0])}, ["x"], n_boot=10)


# ---------------- threshold metrics ----------------
def test_threshold_metrics_hand_computed():
    scores = np.array([0.9, 0.8, 0.6, 0.4, 0.2])
    labels = np.array([True, False, True, False, False])
    m = threshold_metrics(scores, labels, 0.5)           # predicted matches: 0.9, 0.8, 0.6 -> tp=2 fp=1 ; fn=0 ; tn=2
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (2, 1, 0, 2)
    assert m["precision"] == pytest.approx(2 / 3) and m["recall"] == 1.0 and m["f1"] == pytest.approx(0.8)
    assert m["confusion_matrix"] == [[2, 1], [0, 2]]


def test_threshold_metrics_edge_cases():
    m = threshold_metrics(np.array([0.1, 0.2]), np.array([True, False]), 0.9)    # nothing predicted
    assert m["precision"] == 0.0 and m["recall"] == 0.0 and m["f1"] == 0.0 and (m["tp"], m["fn"]) == (0, 1)
    assert threshold_metrics(np.array([0.5]), np.array([False]), 0.1)["recall"] == 0.0   # no true matches at all


def test_gated_pairs_are_never_predicted_matches():
    m = threshold_metrics(np.array([GATED, 0.7]), np.array([True, False]), 0.0)
    assert (m["tp"], m["fn"], m["fp"]) == (0, 1, 1)


def test_choose_threshold_picks_the_best_f1_midpoint():
    scores = np.array([0.9, 0.8, 0.7, 0.3, 0.2, 0.1])
    labels = np.array([True, True, True, False, False, False])
    assert choose_threshold(scores, labels) == pytest.approx(0.5)                  # perfectly separable between 0.7 and 0.3


def test_choose_threshold_prefers_the_higher_cutoff_on_ties():
    scores = np.array([0.9, 0.6, 0.5, 0.4])
    labels = np.array([True, False, True, False])
    tau = choose_threshold(scores, labels)
    best = threshold_metrics(scores, labels, tau)
    for other in (0.45, 0.55, 0.75):
        assert best["f1"] >= threshold_metrics(scores, labels, other)["f1"] - 1e-12


def test_choose_threshold_ignores_gated_pairs_and_validates():
    scores = np.array([0.8, 0.2, GATED, GATED])
    labels = np.array([True, False, True, False])
    assert 0.2 < choose_threshold(scores, labels) < 0.8
    with pytest.raises(ValueError, match="without any true"):
        choose_threshold(np.array([0.1, 0.2]), np.array([False, False]))
    with pytest.raises(ValueError, match="same length"):
        choose_threshold(np.array([0.1]), np.array([True, False]))
    with pytest.raises(ValueError, match="distinct"):
        choose_threshold(np.array([0.5, 0.5]), np.array([True, False]))


def test_choose_threshold_uses_only_what_it_is_given():
    """It cannot depend on data it never sees: the same inputs always give the same answer."""
    s, y = np.array([0.9, 0.4, 0.3]), np.array([True, True, False])
    assert choose_threshold(s, y) == choose_threshold(s.copy(), y.copy())


# ---------------- per-query suggestion decision ----------------
def test_suggestion_metrics_hand_computed():
    out = suggestion_metrics(top_scores=[0.9, 0.7, 0.6, 0.2], top_is_true=[True, False, False, False],
                             has_true_match=[True, True, False, True], tau=0.5)
    assert out["suggestions_made"] == 3 and out["correct_suggestions"] == 1
    assert out["precision"] == pytest.approx(1 / 3) and out["recall"] == pytest.approx(1 / 3)     # 3 queries have a match
    assert out["false_alarms"] == 1 and out["queries_without_match"] == 1


def test_suggestion_metrics_edge_cases():
    out = suggestion_metrics([0.1], [True], [True], tau=0.9)
    assert out["precision"] == 0.0 and out["suggestions_made"] == 0
    assert suggestion_metrics([0.9], [False], [False], 0.5)["recall"] == 0.0


def test_classification_report_text_mentions_both_classes():
    text = classification_report_text([True, False, True, False], [True, False, False, False])
    assert "not a match" in text and "match" in text and "precision" in text
