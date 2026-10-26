from collections.abc import Sequence
from datetime import date

import numpy as np

GATED = -1.0


def category_gate(query_categories: Sequence[str], candidate_categories: Sequence[str]) -> np.ndarray:
    q, c = np.asarray(query_categories, dtype=object), np.asarray(candidate_categories, dtype=object)
    return q[:, None] == c[None, :]


def date_lag_days(lost_date: str, found_date: str) -> int:
    return (date.fromisoformat(found_date) - date.fromisoformat(lost_date)).days


def date_gate(query_dates: Sequence[str], candidate_dates: Sequence[str], *, min_lag: int, max_lag: int) -> np.ndarray:
    if min_lag > max_lag:
        raise ValueError("min_lag cannot be larger than max_lag")
    q = np.array([date.fromisoformat(d).toordinal() for d in query_dates])
    c = np.array([date.fromisoformat(d).toordinal() for d in candidate_dates])
    lag = c[None, :] - q[:, None]
    return (lag >= min_lag) & (lag <= max_lag)


def location_match(query_locations: Sequence[str], candidate_locations: Sequence[str]) -> np.ndarray:
    q, c = np.asarray(query_locations, dtype=object), np.asarray(candidate_locations, dtype=object)
    return q[:, None] == c[None, :]


def combine(
    text_scores: np.ndarray,
    *,
    gates: Sequence[np.ndarray] = (),
    same_location: np.ndarray | None = None,
    location_weight: float = 0.0,
) -> np.ndarray:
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
