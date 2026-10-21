"""Command line for the Phase 9 comparison (TF-IDF vs sentence embeddings, hybrid only if justified).

Run from the project root with the backend venv (pip install -r backend/requirements-semantic.txt):

    python research/experiments/semantic_vs_tfidf/semantic_run.py tune    train + validation only. Never reads a test row.
    python research/experiments/semantic_vs_tfidf/semantic_run.py final   the TEST split, ONCE, with the frozen settings.

Same discipline as Phase 8: `final` refuses to run without a frozen config, if the dataset changed since, or a second time.
Before writing anything, both steps CHECK that the TF-IDF numbers equal the Phase 8 numbers exactly, so the comparison is
guaranteed to be on identical queries, candidates, labels and metrics.
"""
import argparse
import json
import platform
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import semantic_protocol as S  # noqa: E402
import semantic_report as SR  # noqa: E402
from ml.semantic import ModelUnavailable  # noqa: E402

P = S.P
RESULTS_DIR = S.HERE / "results"
PHASE8_RESULTS = S.BASELINE_DIR / "results"


class CompatibilityError(RuntimeError):
    """The TF-IDF numbers in this experiment differ from Phase 8: the comparison would not be fair, so we stop."""


class FinalRunRefused(RuntimeError):
    """`final` was asked to do something that would make the test result untrustworthy."""


def environment() -> dict:
    import sentence_transformers
    import sklearn
    import torch
    import transformers
    return {"python": platform.python_version(), "torch": torch.__version__, "transformers": transformers.__version__,
            "sentence_transformers": sentence_transformers.__version__, "scikit_learn": sklearn.__version__, "numpy": np.__version__}


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _strip_name(variant: dict) -> dict:
    return {k: v for k, v in variant.items() if k != "variant"}


def check_matches_phase8(result: dict, phase8: dict) -> None:
    """The TF-IDF variants here must be IDENTICAL to the Phase 8 results (same queries, labels, thresholds, metrics)."""
    for ours, theirs in S.PHASE8_NAMES.items():
        if _strip_name(result["variants"][ours]) != _strip_name(phase8["variants"][theirs]):
            raise CompatibilityError(f"{ours} does not reproduce Phase 8's {theirs} exactly: the comparison would not be like for like")
    if (result["n_queries"], result["n_candidates"]) != (phase8["n_queries"], phase8["n_candidates"]):
        raise CompatibilityError("query or candidate counts differ from Phase 8")


def tune(dataset: Path = P.DEFAULT_DATASET, out_dir: Path = RESULTS_DIR, *, baseline_dir: Path = PHASE8_RESULTS,
         semantic_factory=None, check_dataset: bool = True) -> dict:
    """Choose every semantic-side setting on VALIDATION, then freeze. Train is used only for TF-IDF and the date window."""
    semantic_factory = semantic_factory or S.make_semantic
    baseline_cfg = json.loads((baseline_dir / "frozen_config.json").read_text(encoding="utf-8"))
    df = P.load_dataset(dataset, check_dataset=check_dataset)
    df = df[df["split"].isin(["train", "validation"])].reset_index(drop=True)      # test rows are dropped before anything else
    matchers = P.fit_matchers(df)
    window = P.train_date_window(df)
    if window != baseline_cfg["date_window"]:
        raise CompatibilityError("the date window differs from Phase 8")
    semantic = semantic_factory()

    lost, found = P.split_pool(df, "validation")
    true, _ = P.truth_matrices(lost, found)
    texts = S.text_scores(matchers, semantic, lost, found)
    comp = S.complementarity(texts["tfidf"], texts["semantic"], true)
    weight, curve = S.choose_hybrid_weight(texts["tfidf"], texts["semantic"], true) if comp["hybrid_justified"] else (None, None)
    scores = S.variant_scores(texts, lost, found, date_window=window, hybrid_weight=weight)
    thresholds = {v: float(S.P.choose_threshold(scores[v].ravel(), true.ravel())) for v in S.active_variants(weight)}
    validation = S.evaluate_split(df, "validation", matchers, semantic, date_window=window, hybrid_weight=weight, thresholds=thresholds)
    phase8_validation = json.loads((baseline_dir / "validation_results.json").read_text(encoding="utf-8"))
    check_matches_phase8(validation, phase8_validation)

    config = {
        "protocol_version": S.PROTOCOL_VERSION, "seed": P.SEED, "environment": environment(), "tuned_using_splits": ["train", "validation"],
        "dataset": {"file": str(Path(dataset).relative_to(P.ROOT)).replace("\\", "/") if Path(dataset).is_relative_to(P.ROOT) else str(dataset),
                    "sha256": P.sha256_file(dataset)},
        "semantic_model": semantic.settings, "text_fields": ["title", "description"],
        "tfidf_settings": matchers["tfidf"].settings, "date_window": window,
        "complementarity_on_validation": comp, "hybrid_built": weight is not None, "hybrid_weight": weight,
        "hybrid_weight_grid": S.HYBRID_WEIGHT_GRID, "hybrid_weight_validation_mrr": curve,
        "hybrid_weight_rule": "highest validation MRR of the text-only hybrid; ties go to the smaller semantic weight; reused for the gated hybrid",
        "thresholds": thresholds, "threshold_rule": "best F1 over all lost x found validation pairs; cut-off = midpoint between neighbouring scores; ties go to the higher cut-off",
        "phase8_check": "TF-IDF variants reproduce the Phase 8 validation results exactly",
    }
    write_json(out_dir / "frozen_config.json", config)
    write_json(out_dir / "validation_results.json", validation)
    return {"config": config, "validation": validation}


def final(dataset: Path = P.DEFAULT_DATASET, out_dir: Path = RESULTS_DIR, *, baseline_dir: Path = PHASE8_RESULTS, rerun: bool = False,
          semantic_factory=None, check_dataset: bool = True) -> dict:
    """Evaluate the TEST split exactly once with the frozen settings, then write the comparison report."""
    semantic_factory = semantic_factory or S.make_semantic
    frozen = out_dir / "frozen_config.json"
    if not frozen.is_file():
        raise FinalRunRefused("run `tune` first: there is no frozen_config.json")
    config = json.loads(frozen.read_text(encoding="utf-8"))
    if P.sha256_file(dataset) != config["dataset"]["sha256"]:
        raise FinalRunRefused("the dataset changed after tuning: run `tune` again before the final evaluation")
    test_file = out_dir / "test_results.json"
    if test_file.exists() and not rerun:
        raise FinalRunRefused("the test split was already evaluated for this comparison. Pass --rerun only if you must, and say so in your write-up.")

    df = P.load_dataset(dataset, check_dataset=check_dataset)
    matchers = P.fit_matchers(df)                                               # TF-IDF: TRAIN rows only
    window = P.train_date_window(df)
    if window != config["date_window"]:
        raise FinalRunRefused("the date window no longer matches the frozen configuration")
    semantic = semantic_factory()
    test = S.evaluate_split(df, "test", matchers, semantic, date_window=window, hybrid_weight=config["hybrid_weight"], thresholds=config["thresholds"])
    check_matches_phase8(test, json.loads((baseline_dir / "test_results.json").read_text(encoding="utf-8")))   # before anything is written
    test["rerun_of_an_earlier_test_evaluation"] = bool(rerun and test_file.exists())

    resources = S.measure_resources(df, "test", matchers, semantic_factory)
    resources["environment"] = environment()
    if rerun and test_file.exists():
        test_file.replace(out_dir / "test_results.previous.json")
    write_json(test_file, test)
    write_json(out_dir / "resources.json", resources)

    validation = json.loads((out_dir / "validation_results.json").read_text(encoding="utf-8"))
    sections = SR.build_all(df, config, matchers, semantic, window)
    (out_dir / "RESULTS.md").write_text(SR.build_results_md(config=config, validation=validation, test=test, resources=resources, sections=sections),
                                        encoding="utf-8")
    return test


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["tune", "final"])
    parser.add_argument("--rerun", action="store_true", help="allow a second test evaluation (recorded as a re-run)")
    args = parser.parse_args(argv)
    try:
        if args.command == "tune":
            out = tune()
            c = out["config"]["complementarity_on_validation"]
            print("tuned on train + validation. Frozen in", RESULTS_DIR / "frozen_config.json")
            print(f"  complementarity: semantic right/TF-IDF wrong = {c['semantic_right_tfidf_wrong']}, TF-IDF right/semantic wrong = {c['tfidf_right_semantic_wrong']}"
                  f" -> hybrid {'built, weight ' + str(out['config']['hybrid_weight']) if out['config']['hybrid_built'] else 'NOT built'}")
            for name, r in out["validation"]["variants"].items():
                k = r["ranking"]
                print(f"  validation {name:16} top1={k['top1_accuracy']:.3f} recall@3={k['recall_at_3']:.3f} mrr={k['mrr']:.3f}")
        else:
            test = final(rerun=args.rerun)
            print("test split evaluated once. Report written to", RESULTS_DIR / "RESULTS.md")
            for name, r in test["variants"].items():
                k = r["ranking"]
                print(f"  test       {name:16} top1={k['top1_accuracy']:.3f} recall@3={k['recall_at_3']:.3f} mrr={k['mrr']:.3f}")
    except (P.DatasetError, FinalRunRefused, CompatibilityError) as exc:
        print("STOPPED:", exc)
        return 1
    except ModelUnavailable as exc:   # a clear message and a clean exit instead of a traceback; the TF-IDF baseline is unaffected
        print("STOPPED: the semantic model is unavailable:", exc)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
