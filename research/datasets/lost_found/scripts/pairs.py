"""Turn reports into labelled lost/found pairs. This is how the dataset is USED (by the Phase 8 baselines).

Labels for a (lost report, found report) pair:
  match          same item_group_id: they describe the same real object
  hard_negative  different object, but in the same confusable_set (same type, colour and brand: easy to confuse)
  easy_negative  a different object that is not in the same confusable_set
Pools never cross splits: a lost report is only ever compared with found reports of the SAME split.
"""
from collections import defaultdict


def label_pair(lost: dict, found: dict) -> str:
    if lost["item_group_id"] == found["item_group_id"]:
        return "match"
    if lost["confusable_set"] == found["confusable_set"]:
        return "hard_negative"
    return "easy_negative"


def split_rows(rows: list[dict], split: str) -> tuple[list[dict], list[dict]]:
    """(lost reports, found reports) of one split."""
    chosen = [r for r in rows if r["split"] == split]
    return [r for r in chosen if r["role"] == "lost"], [r for r in chosen if r["role"] == "found"]


def build_pairs(rows: list[dict], split: str) -> list[dict]:
    """Every lost x found pair inside one split, with its label."""
    lost, found = split_rows(rows, split)
    return [{"lost_id": l["report_id"], "found_id": f["report_id"], "label": label_pair(l, f)} for l in lost for f in found]


def build_queries(rows: list[dict], split: str) -> list[dict]:
    """One retrieval query per lost report: its true matches (possibly none) among the split's found reports.

    A query with no true match is a "should return nothing" case, needed later to choose a score threshold.
    """
    lost, found = split_rows(rows, split)
    by_group = defaultdict(list)
    for f in found:
        by_group[f["item_group_id"]].append(f["report_id"])
    return [{"query_id": l["report_id"], "true_matches": by_group.get(l["item_group_id"], []),
             "candidate_count": len(found)} for l in lost]
