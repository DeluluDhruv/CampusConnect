import sys
from pathlib import Path

RESEARCH = Path(__file__).resolve().parents[1]
for sub in ("datasets/lost_found/scripts", "experiments/baseline_tfidf", "experiments/semantic_vs_tfidf"):
    sys.path.insert(0, str(RESEARCH / sub))
