import sys
from pathlib import Path

# The dataset and experiment scripts are plain files (not installed packages), so make them importable for the tests.
RESEARCH = Path(__file__).resolve().parents[1]
for sub in ("datasets/lost_found/scripts", "experiments/baseline_tfidf", "experiments/semantic_vs_tfidf"):
    sys.path.insert(0, str(RESEARCH / sub))
