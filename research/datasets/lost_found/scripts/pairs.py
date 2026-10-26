from collections import defaultdict


def label_pair(lost: dict, found: dict) -> str:
    if lost["item_group_id"] == found["item_group_id"]:
        return "match"
    if lost["confusable_set"] == found["confusable_set"]:
        return "hard_negative"
    return "easy_negative"


def split_rows(rows: list[dict], split: str) -> tuple[list[dict], list[dict]]:
    chosen = [r for r in rows if r["split"] == split]
    return [r for r in chosen if r["role"] == "lost"], [r for r in chosen if r["role"] == "found"]


def build_pairs(rows: list[dict], split: str) -> list[dict]:
    lost, found = split_rows(rows, split)
    return [
        {"lost_id": lr["report_id"], "found_id": fr["report_id"], "label": label_pair(lr, fr)}
        for lr in lost
        for fr in found
    ]


def build_queries(rows: list[dict], split: str) -> list[dict]:
    lost, found = split_rows(rows, split)
    by_group = defaultdict(list)
    for f in found:
        by_group[f["item_group_id"]].append(f["report_id"])
    return [
        {
            "query_id": lr["report_id"],
            "true_matches": by_group.get(lr["item_group_id"], []),
            "candidate_count": len(found),
        }
        for lr in lost
    ]
