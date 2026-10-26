import hashlib
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DATASET_DIR = ROOT / "research" / "datasets" / "lost_found"
DEFAULT_DATASET = DATASET_DIR / "synthetic_v1" / "reports.csv"
for extra in (ROOT / "backend", DATASET_DIR / "scripts"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import validate as dataset_validator
from ml import signals
from ml.matcher import KeywordOverlapMatcher, TfidfMatcher, rank_candidates
from ml.metrics import (
    choose_threshold,
    classification_report_text,
    cluster_bootstrap_ci,
    per_query_values,
    pessimistic_rank,
    ranking_summary,
    suggestion_metrics,
    threshold_metrics,
)
from ml.text import build_document

PROTOCOL_VERSION = "1.0"
SEED = 42
LOCATION_WEIGHT_GRID = [round(0.05 * i, 2) for i in range(0, 11)]
VARIANTS = (
    "keyword_overlap",
    "tfidf_text",
    "tfidf_text+category",
    "tfidf_text+category+date",
    "tfidf_text+category+date+location",
)
MAIN_VARIANT = "tfidf_text"
REQUIRED_COLUMNS = [
    "report_id",
    "role",
    "item_group_id",
    "confusable_set",
    "category",
    "title",
    "description",
    "location",
    "event_date",
    "completeness",
    "split",
]


class DatasetError(ValueError): ...


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_dataset(path: Path = DEFAULT_DATASET, *, check_dataset: bool = True) -> pd.DataFrame:
    path = Path(path)
    if not path.is_file():
        raise DatasetError(f"dataset file not found: {path}")
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    if df.empty:
        raise DatasetError("the dataset has no rows")
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise DatasetError(f"the dataset is missing required columns: {missing}")
    if check_dataset:
        problems = dataset_validator.check_rows(df.to_dict("records"), expect_eval_splits=True)
        if problems:
            raise DatasetError("the dataset fails its own validation: " + "; ".join(problems[:5]))
    bad_roles = set(df["role"]) - {"lost", "found"}
    if bad_roles:
        raise DatasetError(f"unknown role values: {sorted(bad_roles)}")
    if df["report_id"].duplicated().any():
        raise DatasetError("report_id values must be unique")
    return df


def split_pool(df: pd.DataFrame, split: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    part = df[df["split"] == split]
    if part.empty:
        raise DatasetError(f"split {split!r} has no rows")
    lost, found = (
        part[part["role"] == "lost"].reset_index(drop=True),
        part[part["role"] == "found"].reset_index(drop=True),
    )
    if lost.empty or found.empty:
        raise DatasetError(f"split {split!r} needs both lost and found reports")
    return lost, found


def documents(frame: pd.DataFrame) -> list[str]:
    return [build_document(t, d) for t, d in zip(frame["title"], frame["description"])]


def truth_matrices(lost: pd.DataFrame, found: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    same_object = lost["item_group_id"].to_numpy()[:, None] == found["item_group_id"].to_numpy()[None, :]
    same_family = lost["confusable_set"].to_numpy()[:, None] == found["confusable_set"].to_numpy()[None, :]
    return same_object, same_family & ~same_object


def train_date_window(df: pd.DataFrame) -> dict:
    lost, found = split_pool(df, "train")
    true, _ = truth_matrices(lost, found)
    lags = [signals.date_lag_days(lost["event_date"][i], found["event_date"][j]) for i, j in zip(*np.nonzero(true))]
    if not lags:
        raise DatasetError("no matching pairs in the training split: cannot learn a date window")
    return {"min_lag": int(min(lags)), "max_lag": int(max(lags)), "n_training_matches": len(lags)}


def fit_matchers(df: pd.DataFrame) -> dict:
    train = df[df["split"] == "train"]
    train_docs = documents(train)
    return {"keyword_overlap": KeywordOverlapMatcher().fit(train_docs), "tfidf": TfidfMatcher().fit(train_docs)}


def score_variants(
    matchers: dict, lost: pd.DataFrame, found: pd.DataFrame, *, date_window: dict, location_weight: float
) -> dict[str, np.ndarray]:
    q_docs, c_docs = documents(lost), documents(found)
    text = matchers["tfidf"].similarity(q_docs, c_docs)
    cat = signals.category_gate(lost["category"], found["category"])
    date_ok = signals.date_gate(
        lost["event_date"], found["event_date"], min_lag=date_window["min_lag"], max_lag=date_window["max_lag"]
    )
    same_loc = signals.location_match(lost["location"], found["location"])
    return {
        "keyword_overlap": matchers["keyword_overlap"].similarity(q_docs, c_docs),
        "tfidf_text": text,
        "tfidf_text+category": signals.combine(text, gates=[cat]),
        "tfidf_text+category+date": signals.combine(text, gates=[cat, date_ok]),
        "tfidf_text+category+date+location": signals.combine(
            text, gates=[cat, date_ok], same_location=same_loc, location_weight=location_weight
        ),
    }


def query_ranks(scores: np.ndarray, true: np.ndarray) -> list[int | None]:
    return [pessimistic_rank(scores[i], true[i]) for i in range(scores.shape[0])]


def validation_mrr(scores: np.ndarray, true: np.ndarray) -> float:
    ranks = [r for r in query_ranks(scores, true) if r is not None]
    return ranking_summary(ranks)["mrr"]


def choose_location_weight(matchers, df, date_window) -> tuple[float, dict]:
    lost, found = split_pool(df, "validation")
    true, _ = truth_matrices(lost, found)
    curve = {}
    for w in LOCATION_WEIGHT_GRID:
        s = score_variants(matchers, lost, found, date_window=date_window, location_weight=w)[
            "tfidf_text+category+date+location"
        ]
        curve[str(w)] = validation_mrr(s, true)
    best = max(LOCATION_WEIGHT_GRID, key=lambda w: (round(curve[str(w)], 12), -w))
    return best, curve


def choose_thresholds(score_sets: dict[str, np.ndarray], true: np.ndarray) -> dict[str, float]:
    return {name: choose_threshold(s.ravel(), true.ravel()) for name, s in score_sets.items()}


def failure_kind(scores_row: np.ndarray, true_row: np.ndarray, hard_row: np.ndarray) -> str:
    rank = pessimistic_rank(scores_row, true_row)
    if rank == 1:
        return "correct"
    wrong = ~true_row
    top_wrong = scores_row[wrong].max()
    if top_wrong <= 0:
        return "no_overlap_at_all"
    tied = wrong & (scores_row == top_wrong)
    return "hard_negative_first" if (tied & hard_row).any() else "easy_negative_first"


def evaluate_variant(
    name: str,
    scores: np.ndarray,
    lost: pd.DataFrame,
    found: pd.DataFrame,
    true: np.ndarray,
    hard: np.ndarray,
    tau: float,
) -> dict:
    ranks = query_ranks(scores, true)
    has_match = np.array([r is not None for r in ranks])
    matched_ranks = [r for r in ranks if r is not None]
    summary = ranking_summary(matched_ranks)
    clusters = lost["confusable_set"].to_numpy()[has_match]
    ci = cluster_bootstrap_ci(per_query_values(matched_ranks), clusters, seed=SEED)
    summary["confidence_95_by_family"] = {k: [round(lo, 4), round(hi, 4)] for k, (lo, hi) in ci.items()}
    summary["n_families"] = int(len(set(clusters.tolist())))
    summary["queries_without_true_match_excluded"] = int((~has_match).sum())

    kinds = [failure_kind(scores[i], true[i], hard[i]) for i in np.flatnonzero(has_match)]
    by_completeness = {}
    for kind in sorted(set(lost["completeness"])):
        idx = [n for n, i in enumerate(np.flatnonzero(has_match)) if lost["completeness"][i] == kind]
        if idx:
            rr = [matched_ranks[n] for n in idx]
            by_completeness[kind] = {"n_queries": len(idx), "top1_accuracy": float(np.mean(np.array(rr) == 1))}

    pair_scores, pair_true = scores.ravel(), true.ravel()
    pair = threshold_metrics(pair_scores, pair_true, tau)
    predicted = pair_scores >= tau
    pair["false_positives_that_are_hard_negatives"] = int(np.sum(predicted & hard.ravel()))
    pair["false_positives_that_are_easy_negatives"] = int(np.sum(predicted & ~pair_true & ~hard.ravel()))
    pair["classification_report"] = classification_report_text(pair_true, predicted)

    top_scores = scores.max(axis=1)
    top_is_true = np.array([r == 1 for r in ranks])
    suggestion = suggestion_metrics(top_scores, top_is_true, has_match, tau)

    return {
        "variant": name,
        "ranking": summary,
        "first_wrong_candidate_kinds": {k: kinds.count(k) for k in sorted(set(kinds))},
        "top1_by_query_completeness": by_completeness,
        "threshold": pair,
        "suggestion_decision": suggestion,
        "pair_counts": {
            "pairs": int(true.size),
            "true_matches": int(true.sum()),
            "hard_negatives": int(hard.sum()),
            "easy_negatives": int(true.size - true.sum() - hard.sum()),
        },
    }


def evaluate_split(
    df: pd.DataFrame,
    split: str,
    matchers: dict,
    *,
    date_window: dict,
    location_weight: float,
    thresholds: dict[str, float],
) -> dict:
    lost, found = split_pool(df, split)
    true, hard = truth_matrices(lost, found)
    scores = score_variants(matchers, lost, found, date_window=date_window, location_weight=location_weight)
    return {
        "split": split,
        "n_queries": int(len(lost)),
        "n_candidates": int(len(found)),
        "variants": {v: evaluate_variant(v, scores[v], lost, found, true, hard, thresholds[v]) for v in VARIANTS},
    }


def measure_latency(matchers: dict, df: pd.DataFrame, split: str, repeats: int = 20) -> dict:
    lost, found = split_pool(df, split)
    tfidf = matchers["tfidf"]
    candidates = tfidf.transform(documents(found))
    queries = documents(lost)
    times = []
    for _ in range(repeats):
        for q in queries:
            t0 = time.perf_counter()
            s = np.asarray((tfidf.transform([q]) @ candidates.T).todense())[0]
            rank_candidates(s, list(range(len(s))))
            times.append((time.perf_counter() - t0) * 1000)
    arr = np.asarray(times)
    return {
        "what": "milliseconds to vectorise one query, score it against every candidate and sort (candidate vectors precomputed)",
        "pool_size": int(len(found)),
        "measurements": int(arr.size),
        "median_ms": round(float(np.median(arr)), 3),
        "p95_ms": round(float(np.percentile(arr, 95)), 3),
        "note": "machine-dependent; compare only on the same machine",
    }
