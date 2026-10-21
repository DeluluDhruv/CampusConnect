"""Optional structured signals (category, date, location), kept apart from the text so each can be measured alone.

Every signal here is a plain rule you can read:
  * category gate : a found item can only match a lost item of the SAME category.
  * date gate     : the item must be found no earlier than it was lost, and not later than the longest gap seen
                    between matching reports in the TRAINING split (the window is learned from training data only).
  * location bonus: add `weight` to the score when both reports name the same place. The weight is chosen on the
                    VALIDATION split, never by hand and never on the test split.

A "gate" removes a candidate completely (its score becomes GATED = -1, below any real similarity).
"""
from collections.abc import Sequence
from datetime import date

import numpy as np

GATED = -1.0


def category_gate(query_categories: Sequence[str], candidate_categories: Sequence[str]) -> np.ndarray:
    """True where the two reports have the same category. Shape (queries, candidates)."""
    q, c = np.asarray(query_categories, dtype=object), np.asarray(candidate_categories, dtype=object)
    return q[:, None] == c[None, :]


def date_lag_days(lost_date: str, found_date: str) -> int:
    """How many days after the loss the item was found (negative if 'found' before 'lost')."""
    return (date.fromisoformat(found_date) - date.fromisoformat(lost_date)).days


def date_gate(query_dates: Sequence[str], candidate_dates: Sequence[str], *, min_lag: int, max_lag: int) -> np.ndarray:
    """True where min_lag <= (found date - lost date) <= max_lag. Dates are ISO strings (YYYY-MM-DD)."""
    if min_lag > max_lag:
        raise ValueError("min_lag cannot be larger than max_lag")
    q = np.array([date.fromisoformat(d).toordinal() for d in query_dates])
    c = np.array([date.fromisoformat(d).toordinal() for d in candidate_dates])
    lag = c[None, :] - q[:, None]
    return (lag >= min_lag) & (lag <= max_lag)


def location_match(query_locations: Sequence[str], candidate_locations: Sequence[str]) -> np.ndarray:
    """True where both reports name the same location."""
    q, c = np.asarray(query_locations, dtype=object), np.asarray(candidate_locations, dtype=object)
    return q[:, None] == c[None, :]


def combine(text_scores: np.ndarray, *, gates: Sequence[np.ndarray] = (), same_location: np.ndarray | None = None,
            location_weight: float = 0.0) -> np.ndarray:
    """Final score = text similarity (+ location bonus), with gated-out candidates set to GATED."""
    if location_weight < 0:
        raise ValueError("location_weight cannot be negative")
    scores = text_scores.astype(float).copy()
    if same_location is not None and location_weight:
        scores = scores + location_weight * same_location
    for gate in gates:
        if gate.shape != scores.shape:
            raise ValueError("every gate must have the same shape as the score matrix")
        scores = np.where(gate, scores, GATED)
    return scores
