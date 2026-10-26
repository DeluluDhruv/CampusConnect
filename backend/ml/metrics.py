from collections.abc import Sequence

import numpy as np
from sklearn.metrics import classification_report

GATED = -1.0


def pessimistic_rank(scores_row: np.ndarray, is_true: np.ndarray) -> int | None:
    scores_row, is_true = np.asarray(scores_row, dtype=float), np.asarray(is_true, dtype=bool)
    if scores_row.shape != is_true.shape:
        raise ValueError("scores and truth flags must have the same length")
    if not is_true.any():
        return None
    best_true = scores_row[is_true].max()
    wrong_at_least_as_good = int(np.sum((~is_true) & (scores_row >= best_true)))
    return 1 + wrong_at_least_as_good


def ranking_summary(ranks: Sequence[int]) -> dict:
    r = np.asarray(ranks, dtype=float)
    if r.size == 0:
        raise ValueError("no queries with a true match: ranking metrics are undefined")
    if (r < 1).any():
        raise ValueError("ranks start at 1")
    return {
        "n_queries": int(r.size),
        "top1_accuracy": float(np.mean(r == 1)),
        "recall_at_3": float(np.mean(r <= 3)),
        "mrr": float(np.mean(1.0 / r)),
    }


def per_query_values(ranks: Sequence[int]) -> dict[str, np.ndarray]:
    r = np.asarray(ranks, dtype=float)
    return {"top1_accuracy": (r == 1).astype(float), "recall_at_3": (r <= 3).astype(float), "mrr": 1.0 / r}


def cluster_bootstrap_ci(
    values: dict[str, np.ndarray], clusters: Sequence, *, n_boot: int = 2000, seed: int = 42, level: float = 0.95
) -> dict[str, tuple[float, float]]:
    clusters = np.asarray(clusters)
    if not all(len(v) == len(clusters) for v in values.values()):
        raise ValueError("every metric needs one value per query")
    names = sorted(set(clusters.tolist()))
    members = {c: np.flatnonzero(clusters == c) for c in names}
    rng = np.random.default_rng(seed)
    draws = {k: np.empty(n_boot) for k in values}
    for b in range(n_boot):
        picked = rng.integers(0, len(names), size=len(names))
        idx = np.concatenate([members[names[i]] for i in picked])
        for k, v in values.items():
            draws[k][b] = v[idx].mean()
    lo, hi = (1 - level) / 2 * 100, (1 + level) / 2 * 100
    return {k: (float(np.percentile(d, lo)), float(np.percentile(d, hi))) for k, d in draws.items()}


def paired_cluster_bootstrap_difference(
    a: Sequence[float],
    b: Sequence[float],
    clusters: Sequence,
    *,
    n_boot: int = 2000,
    seed: int = 42,
    level: float = 0.95,
) -> dict:
    a, b, clusters = np.asarray(a, dtype=float), np.asarray(b, dtype=float), np.asarray(clusters)
    if not (len(a) == len(b) == len(clusters)):
        raise ValueError("a, b and clusters need one entry per query")
    if len(a) == 0:
        raise ValueError("no queries to compare")
    d = a - b
    ci = cluster_bootstrap_ci({"d": d}, clusters, n_boot=n_boot, seed=seed, level=level)["d"]
    return {
        "mean_difference": float(d.mean()),
        "interval": [float(ci[0]), float(ci[1])],
        "a_better": int((d > 0).sum()),
        "b_better": int((d < 0).sum()),
        "tied": int((d == 0).sum()),
        "n_queries": int(len(d)),
        "clear_difference": bool(ci[0] > 0 or ci[1] < 0),
    }


def threshold_metrics(scores: np.ndarray, labels: np.ndarray, tau: float) -> dict:
    scores, labels = np.asarray(scores, dtype=float), np.asarray(labels, dtype=bool)
    predicted = scores >= tau
    tp, fp = int(np.sum(predicted & labels)), int(np.sum(predicted & ~labels))
    fn, tn = int(np.sum(~predicted & labels)), int(np.sum(~predicted & ~labels))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "tau": float(tau),
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "confusion_matrix": [[tn, fp], [fn, tp]],
        "confusion_matrix_layout": "[[true negative, false positive], [false negative, true positive]]",
    }


def choose_threshold(scores: np.ndarray, labels: np.ndarray) -> float:
    scores, labels = np.asarray(scores, dtype=float), np.asarray(labels, dtype=bool)
    if scores.shape != labels.shape:
        raise ValueError("scores and labels must have the same length")
    if not labels.any():
        raise ValueError("cannot choose a threshold without any true match pairs")
    order = np.argsort(-scores, kind="stable")
    s, y = scores[order], labels[order].astype(int)
    tp = np.cumsum(y)
    n_pos = int(y.sum())
    best_f1, best_tau = -1.0, None
    for i in range(len(s) - 1):
        if s[i] > s[i + 1] and s[i + 1] > GATED:
            precision, recall = tp[i] / (i + 1), tp[i] / n_pos
            f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
            if f1 > best_f1:
                best_f1, best_tau = f1, float((s[i] + s[i + 1]) / 2)
    if best_tau is None:
        raise ValueError("not enough distinct scores to choose a threshold")
    return best_tau


def suggestion_metrics(
    top_scores: Sequence[float], top_is_true: Sequence[bool], has_true_match: Sequence[bool], tau: float
) -> dict:
    top, ok, has = (
        np.asarray(top_scores, dtype=float),
        np.asarray(top_is_true, dtype=bool),
        np.asarray(has_true_match, dtype=bool),
    )
    made = top >= tau
    correct = made & ok
    n_made, n_correct = int(made.sum()), int(correct.sum())
    return {
        "tau": float(tau),
        "queries": int(len(top)),
        "suggestions_made": n_made,
        "correct_suggestions": n_correct,
        "precision": n_correct / n_made if n_made else 0.0,
        "recall": n_correct / int(has.sum()) if has.any() else 0.0,
        "false_alarms": int((made & ~has).sum()),
        "queries_without_match": int((~has).sum()),
    }


def classification_report_text(labels: Sequence[bool], predicted: Sequence[bool]) -> str:
    return classification_report(
        np.asarray(labels, dtype=int),
        np.asarray(predicted, dtype=int),
        labels=[0, 1],
        target_names=["not a match", "match"],
        zero_division=0,
    )
