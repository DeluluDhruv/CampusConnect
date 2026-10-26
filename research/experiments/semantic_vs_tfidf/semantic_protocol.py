import platform
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
BASELINE_DIR = HERE.parent / "baseline_tfidf"
if str(BASELINE_DIR) not in sys.path:
    sys.path.insert(0, str(BASELINE_DIR))

import protocol as P
from ml import signals
from ml.matcher import rank_candidates
from ml.metrics import per_query_values, paired_cluster_bootstrap_difference
from ml.semantic import SentenceEmbeddingMatcher
from ml.text import build_embedding_text

PROTOCOL_VERSION = "1.0"
CACHE_DIR = P.ROOT / "research" / "models_cache"
HYBRID_WEIGHT_GRID = [round(0.1 * i, 1) for i in range(0, 11)]
MIN_COMPLEMENTARY_QUERIES = 2
TEXT_VARIANTS = ("tfidf_text", "semantic_text", "hybrid_text")
GATED_VARIANTS = ("tfidf_gated", "semantic_gated", "hybrid_gated")
PHASE8_NAMES = {"tfidf_text": "tfidf_text", "tfidf_gated": "tfidf_text+category+date"}
LABELS = {
    "tfidf_text": "T1 TF-IDF (text only)",
    "semantic_text": "S1 sentence embedding (text only)",
    "hybrid_text": "H1 hybrid (text only)",
    "tfidf_gated": "T2 TF-IDF + category + date",
    "semantic_gated": "S2 embedding + category + date",
    "hybrid_gated": "H2 hybrid + category + date",
}


def embedding_texts(frame) -> list[str]:
    return [build_embedding_text(t, d) for t, d in zip(frame["title"], frame["description"])]


def make_semantic(*, local_files_only: bool = False, **kwargs) -> SentenceEmbeddingMatcher:
    return SentenceEmbeddingMatcher(cache_dir=CACHE_DIR, local_files_only=local_files_only, **kwargs)


def text_scores(matchers: dict, semantic: SentenceEmbeddingMatcher, lost, found) -> dict[str, np.ndarray]:
    return {
        "tfidf": matchers["tfidf"].similarity(P.documents(lost), P.documents(found)),
        "semantic": semantic.similarity(embedding_texts(lost), embedding_texts(found)),
    }


def combine_hybrid(tfidf: np.ndarray, semantic: np.ndarray, weight: float) -> np.ndarray:
    if not 0.0 <= weight <= 1.0:
        raise ValueError("the hybrid weight must be between 0 and 1")
    return weight * semantic + (1.0 - weight) * tfidf


def variant_scores(
    texts: dict, lost, found, *, date_window: dict, hybrid_weight: float | None
) -> dict[str, np.ndarray]:
    cat = signals.category_gate(lost["category"], found["category"])
    date_ok = signals.date_gate(
        lost["event_date"], found["event_date"], min_lag=date_window["min_lag"], max_lag=date_window["max_lag"]
    )
    gate = lambda m: signals.combine(m, gates=[cat, date_ok])
    out = {
        "tfidf_text": texts["tfidf"],
        "semantic_text": texts["semantic"],
        "tfidf_gated": gate(texts["tfidf"]),
        "semantic_gated": gate(texts["semantic"]),
    }
    if hybrid_weight is not None:
        hybrid = combine_hybrid(texts["tfidf"], texts["semantic"], hybrid_weight)
        out["hybrid_text"], out["hybrid_gated"] = hybrid, gate(hybrid)
    return out


def active_variants(hybrid_weight: float | None) -> tuple[str, ...]:
    base = ("tfidf_text", "semantic_text", "tfidf_gated", "semantic_gated")
    return base + (("hybrid_text", "hybrid_gated") if hybrid_weight is not None else ())


def top1_correct(scores: np.ndarray, true: np.ndarray) -> np.ndarray:
    ranks = P.query_ranks(scores, true)
    return np.array([r == 1 for r in ranks if r is not None])


def complementarity(tfidf: np.ndarray, semantic: np.ndarray, true: np.ndarray) -> dict:
    t, s = top1_correct(tfidf, true), top1_correct(semantic, true)
    a, b = int(np.sum(s & ~t)), int(np.sum(t & ~s))
    return {
        "semantic_right_tfidf_wrong": a,
        "tfidf_right_semantic_wrong": b,
        "both_right": int(np.sum(s & t)),
        "both_wrong": int(np.sum(~s & ~t)),
        "n_queries_with_match": int(len(t)),
        "required_each": MIN_COMPLEMENTARY_QUERIES,
        "hybrid_justified": bool(a >= MIN_COMPLEMENTARY_QUERIES and b >= MIN_COMPLEMENTARY_QUERIES),
    }


def choose_hybrid_weight(tfidf: np.ndarray, semantic: np.ndarray, true: np.ndarray) -> tuple[float, dict]:
    curve = {}
    for w in HYBRID_WEIGHT_GRID:
        curve[str(w)] = P.validation_mrr(combine_hybrid(tfidf, semantic, w), true)
    best = max(HYBRID_WEIGHT_GRID, key=lambda w: (round(curve[str(w)], 12), -w))
    return best, curve


def evaluate_split(
    df,
    split: str,
    matchers: dict,
    semantic: SentenceEmbeddingMatcher,
    *,
    date_window: dict,
    hybrid_weight: float | None,
    thresholds: dict[str, float],
) -> dict:
    lost, found = P.split_pool(df, split)
    true, hard = P.truth_matrices(lost, found)
    scores = variant_scores(
        text_scores(matchers, semantic, lost, found), lost, found, date_window=date_window, hybrid_weight=hybrid_weight
    )
    variants = {
        v: P.evaluate_variant(v, scores[v], lost, found, true, hard, thresholds[v])
        for v in active_variants(hybrid_weight)
    }
    return {
        "split": split,
        "n_queries": int(len(lost)),
        "n_candidates": int(len(found)),
        "variants": variants,
        "paired_mrr_comparisons": paired_comparisons(scores, lost, true, hybrid_weight),
    }


def paired_comparisons(scores: dict, lost, true: np.ndarray, hybrid_weight: float | None) -> dict:
    has = true.any(axis=1)
    clusters = lost["confusable_set"].to_numpy()[has]

    def rr(name):
        return per_query_values([r for r in P.query_ranks(scores[name], true) if r is not None])["mrr"]

    pairs = [("semantic_text", "tfidf_text"), ("semantic_gated", "tfidf_gated")]
    if hybrid_weight is not None:
        pairs += [
            ("hybrid_text", "tfidf_text"),
            ("hybrid_text", "semantic_text"),
            ("hybrid_gated", "tfidf_gated"),
            ("hybrid_gated", "semantic_gated"),
        ]
    return {
        f"{a} minus {b}": paired_cluster_bootstrap_difference(rr(a), rr(b), clusters, seed=P.SEED) for a, b in pairs
    }


def peak_working_set_mb() -> float | None:
    try:
        import ctypes
        from ctypes import wintypes as w

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", w.DWORD),
                ("PageFaultCount", w.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        kernel, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
        kernel.GetCurrentProcess.restype = w.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.POINTER(Counters), w.DWORD]
        c = Counters()
        c.cb = ctypes.sizeof(c)
        if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(c), c.cb):
            return None
        return round(c.PeakWorkingSetSize / 1e6, 1)
    except Exception:
        return None


def measure_resources(df, split: str, matchers: dict, semantic_factory, repeats: int = 10) -> dict:
    t0 = time.perf_counter()
    semantic = semantic_factory()
    semantic.load()
    load_seconds = time.perf_counter() - t0

    all_texts = embedding_texts(df)
    t0 = time.perf_counter()
    semantic.encode(all_texts)
    encode_seconds = time.perf_counter() - t0

    lost, found = P.split_pool(df, split)
    candidates = semantic.encode(embedding_texts(found))
    queries = embedding_texts(lost)
    times = []
    for _ in range(repeats):
        for q in queries:
            t = time.perf_counter()
            s = (semantic.encode([q]) @ candidates.T)[0]
            rank_candidates(s, list(range(len(s))))
            times.append((time.perf_counter() - t) * 1000)
    arr = np.asarray(times)
    cache_bytes = sum(p.stat().st_size for p in CACHE_DIR.rglob("*") if p.is_file()) if CACHE_DIR.exists() else 0
    return {
        "device": "cpu",
        "model_load_seconds_from_cache": round(load_seconds, 2),
        "encode_all_reports": {
            "reports": len(all_texts),
            "seconds": round(encode_seconds, 2),
            "reports_per_second": round(len(all_texts) / encode_seconds, 1),
        },
        "per_query_ms": {
            "what": "encode one query + score it against the precomputed candidate vectors + sort",
            "pool_size": int(len(found)),
            "measurements": int(arr.size),
            "median_ms": round(float(np.median(arr)), 3),
            "p95_ms": round(float(np.percentile(arr, 95)), 3),
        },
        "tfidf_per_query_ms_for_comparison": P.measure_latency(matchers, df, split),
        "model_cache_megabytes": round(cache_bytes / 1e6, 1),
        "peak_process_memory_mb_whole_run": peak_working_set_mb(),
        "platform": platform.platform(),
        "note": "machine-dependent; the first-ever model download (about 91.6 MB) took about 28 s on this machine and is not repeated",
    }


def per_query_table(scores: dict, lost, found, true, hard) -> list[dict]:
    rows = []
    for i in range(len(lost)):
        if not true[i].any():
            continue
        rows.append(
            {
                "query_id": lost["report_id"][i],
                "completeness": lost["completeness"][i],
                **{v: P.pessimistic_rank(scores[v][i], true[i]) for v in scores},
            }
        )
    return rows
