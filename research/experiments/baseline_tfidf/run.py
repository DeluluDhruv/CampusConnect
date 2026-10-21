"""Command line for the Phase 8 baseline experiment.

Run from the project root, using the backend virtual environment (pip install -r backend/requirements-ml.txt):

    python research/experiments/baseline_tfidf/run.py tune      choose settings on TRAIN + VALIDATION only. Never reads a test row.
    python research/experiments/baseline_tfidf/run.py final     evaluate the TEST split ONCE with the frozen settings.

Why two steps: if you look at test results while still choosing settings, the test stops being a fair, unseen exam. `tune`
writes results/frozen_config.json; `final` refuses to run without it, refuses if the dataset changed since, and refuses to
run a second time (unless you pass --rerun, which is recorded in the results as a re-run).
"""
import argparse
import json
import platform
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import scipy
import sklearn

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol as P  # noqa: E402
import report as R  # noqa: E402

RESULTS_DIR = P.HERE / "results"


def environment() -> dict:
    return {"python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__, "scipy": scipy.__version__,
            "scikit_learn": sklearn.__version__}


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def tune(dataset: Path = P.DEFAULT_DATASET, out_dir: Path = RESULTS_DIR, *, check_dataset: bool = True) -> dict:
    """Choose every setting using TRAIN and VALIDATION rows only, then freeze them."""
    df = P.load_dataset(dataset, check_dataset=check_dataset)
    df = df[df["split"].isin(["train", "validation"])].reset_index(drop=True)   # the test rows are dropped here, before anything else
    matchers = P.fit_matchers(df)
    window = P.train_date_window(df)
    weight, curve = P.choose_location_weight(matchers, df, window)

    lost, found = P.split_pool(df, "validation")
    true, _ = P.truth_matrices(lost, found)
    val_scores = P.score_variants(matchers, lost, found, date_window=window, location_weight=weight)
    thresholds = P.choose_thresholds(val_scores, true)
    validation = P.evaluate_split(df, "validation", matchers, date_window=window, location_weight=weight, thresholds=thresholds)

    config = {
        "protocol_version": P.PROTOCOL_VERSION, "seed": P.SEED, "environment": environment(),
        "dataset": {"file": str(Path(dataset).relative_to(P.ROOT)).replace("\\", "/") if Path(dataset).is_relative_to(P.ROOT) else str(dataset),
                    "sha256": P.sha256_file(dataset)},
        "text_fields": ["title", "description"], "fitted_on": "train split only",
        "tfidf_settings": matchers["tfidf"].settings, "date_window": window,
        "location_weight": weight, "location_weight_grid": P.LOCATION_WEIGHT_GRID, "location_weight_validation_mrr": curve,
        "location_weight_rule": "highest validation MRR; ties go to the smaller weight",
        "thresholds": thresholds, "threshold_rule": "best F1 over all lost x found validation pairs; cut-off = midpoint between neighbouring scores; ties go to the higher cut-off",
        "tuned_using_splits": ["train", "validation"],
    }
    write_json(out_dir / "frozen_config.json", config)
    write_json(out_dir / "validation_results.json", validation)
    return {"config": config, "validation": validation}


class FinalRunRefused(RuntimeError):
    """`final` was asked to do something that would make the test result untrustworthy."""


def final(dataset: Path = P.DEFAULT_DATASET, out_dir: Path = RESULTS_DIR, *, rerun: bool = False, check_dataset: bool = True) -> dict:
    """Evaluate the TEST split exactly once with the frozen settings."""
    frozen = out_dir / "frozen_config.json"
    if not frozen.is_file():
        raise FinalRunRefused("run `tune` first: there is no frozen_config.json")
    config = json.loads(frozen.read_text(encoding="utf-8"))
    if P.sha256_file(dataset) != config["dataset"]["sha256"]:
        raise FinalRunRefused("the dataset changed after tuning: run `tune` again before the final evaluation")
    test_file = out_dir / "test_results.json"
    if test_file.exists() and not rerun:
        raise FinalRunRefused("the test split was already evaluated. Looking again would turn it into a tuning set. "
                              "Pass --rerun only if you must, and say so in your write-up.")
    df = P.load_dataset(dataset, check_dataset=check_dataset)
    matchers = P.fit_matchers(df)                                   # still TRAIN rows only
    window = P.train_date_window(df)
    if window != config["date_window"]:
        raise FinalRunRefused("the date window no longer matches the frozen configuration")
    test = P.evaluate_split(df, "test", matchers, date_window=window, location_weight=config["location_weight"], thresholds=config["thresholds"])
    test["rerun_of_an_earlier_test_evaluation"] = bool(rerun and test_file.exists())
    latency = P.measure_latency(matchers, df, "test")
    latency["environment"] = environment()
    if rerun and test_file.exists():
        test_file.replace(out_dir / "test_results.previous.json")
    write_json(test_file, test)
    write_json(out_dir / "latency.json", latency)

    validation = json.loads((out_dir / "validation_results.json").read_text(encoding="utf-8"))
    examples = {"validation": R.build_examples(df, "validation", matchers, date_window=window, location_weight=config["location_weight"]),
                "test": R.build_examples(df, "test", matchers, date_window=window, location_weight=config["location_weight"])}
    (out_dir / "RESULTS.md").write_text(R.build_results_md(config=config, validation=validation, test=test, examples=examples, latency=latency),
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
            print("tuned on train + validation. Settings frozen in", RESULTS_DIR / "frozen_config.json")
            for name, r in out["validation"]["variants"].items():
                k = r["ranking"]
                print(f"  validation {name:36} top1={k['top1_accuracy']:.3f} recall@3={k['recall_at_3']:.3f} mrr={k['mrr']:.3f}")
        else:
            test = final(rerun=args.rerun)
            print("test split evaluated once. Report written to", RESULTS_DIR / "RESULTS.md")
            for name, r in test["variants"].items():
                k = r["ranking"]
                print(f"  test       {name:36} top1={k['top1_accuracy']:.3f} recall@3={k['recall_at_3']:.3f} mrr={k['mrr']:.3f}")
    except (P.DatasetError, FinalRunRefused) as exc:
        print("STOPPED:", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
