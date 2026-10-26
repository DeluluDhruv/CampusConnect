import numpy as np

import protocol as P
from ml.matcher import rank_candidates
from ml.metrics import pessimistic_rank

VARIANT_LABELS = {
    "keyword_overlap": "B0 keyword overlap (Jaccard)",
    "tfidf_text": "B1 TF-IDF + cosine (title + description)",
    "tfidf_text+category": "B1 + category gate",
    "tfidf_text+category+date": "B1 + category + date window",
    "tfidf_text+category+date+location": "B1 + category + date + location bonus",
}


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def ranking_table(result: dict) -> str:
    rows = [
        "| Variant | Queries | Top-1 accuracy | Recall@3 | MRR | 95% interval for Top-1 (by family) |",
        "|---|---|---|---|---|---|",
    ]
    for v in P.VARIANTS:
        r = result["variants"][v]["ranking"]
        lo, hi = r["confidence_95_by_family"]["top1_accuracy"]
        rows.append(
            f"| {VARIANT_LABELS[v]} | {r['n_queries']} | {pct(r['top1_accuracy'])} | {pct(r['recall_at_3'])} | {r['mrr']:.3f} | {pct(lo)} to {pct(hi)} |"
        )
    return "\n".join(rows)


def threshold_table(result: dict) -> str:
    rows = [
        "| Variant | tau | Precision | Recall | F1 | TP | FP (hard / easy) | FN | TN |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for v in P.VARIANTS:
        t = result["variants"][v]["threshold"]
        rows.append(
            f"| {VARIANT_LABELS[v]} | {t['tau']:.3f} | {pct(t['precision'])} | {pct(t['recall'])} | {t['f1']:.3f} | {t['tp']} | "
            f"{t['fp']} ({t['false_positives_that_are_hard_negatives']} / {t['false_positives_that_are_easy_negatives']}) | {t['fn']} | {t['tn']} |"
        )
    return "\n".join(rows)


def suggestion_table(result: dict) -> str:
    rows = [
        "| Variant | Suggestions made | Correct | Precision | Recall | False alarms (queries with no match) |",
        "|---|---|---|---|---|---|",
    ]
    for v in P.VARIANTS:
        s = result["variants"][v]["suggestion_decision"]
        rows.append(
            f"| {VARIANT_LABELS[v]} | {s['suggestions_made']} | {s['correct_suggestions']} | {pct(s['precision'])} | {pct(s['recall'])} | {s['false_alarms']} of {s['queries_without_match']} |"
        )
    return "\n".join(rows)


def failure_table(result: dict) -> str:
    kinds = ["correct", "hard_negative_first", "easy_negative_first", "no_overlap_at_all"]
    rows = ["| Variant | " + " | ".join(kinds) + " |", "|---|" + "---|" * len(kinds)]
    for v in P.VARIANTS:
        c = result["variants"][v]["first_wrong_candidate_kinds"]
        rows.append(f"| {VARIANT_LABELS[v]} | " + " | ".join(str(c.get(k, 0)) for k in kinds) + " |")
    return "\n".join(rows)


def completeness_table(result: dict, variant: str = P.MAIN_VARIANT) -> str:
    b = result["variants"][variant]["top1_by_query_completeness"]
    rows = ["| Lost report is... | Queries | Top-1 accuracy |", "|---|---|---|"]
    for kind, v in b.items():
        rows.append(f"| {kind} | {v['n_queries']} | {pct(v['top1_accuracy'])} |")
    return "\n".join(rows)


def _label(true_row, hard_row, j) -> str:
    return "TRUE MATCH" if true_row[j] else "hard negative (look-alike)" if hard_row[j] else "easy negative"


def build_examples(
    df, split: str, matchers: dict, variant: str = P.MAIN_VARIANT, per_kind: int = 3, *, date_window, location_weight
) -> str:
    lost, found = P.split_pool(df, split)
    true, hard = P.truth_matrices(lost, found)
    scores = P.score_variants(matchers, lost, found, date_window=date_window, location_weight=location_weight)[variant]
    order = np.argsort(lost["report_id"].to_numpy())
    tfidf = matchers["tfidf"]

    def text(frame, i):
        t, d = frame["title"][i], frame["description"][i]
        return f"**{t}**" + (f" - {d}" if d else " - *(no description)*")

    def show(i: int, why: str) -> str:
        ranked = rank_candidates(scores[i], list(range(len(found))))
        lines = [
            f"- **Query {lost['report_id'][i]}** ({why}, lost report is `{lost['completeness'][i]}`): {text(lost, i)}"
        ]
        for place, (j, s) in enumerate(ranked[:3], start=1):
            terms = (
                ", ".join(
                    f"{w} ({c:.2f})"
                    for w, c in tfidf.explain(P.documents(lost.iloc[[i]])[0], P.documents(found.iloc[[j]])[0], 3)
                )
                or "none"
            )
            lines.append(
                f"  - #{place} `{found['report_id'][j]}` score {s:.3f} - {_label(true[i], hard[i], j)}. {text(found, j)}  \n    words that raised the score: {terms}"
            )
        ranks = pessimistic_rank(scores[i], true[i])
        if ranks is not None and ranks > 3:
            j = int(np.flatnonzero(true[i])[np.argmax(scores[i][true[i]])])
            lines.append(
                f"  - The true match `{found['report_id'][j]}` was ranked #{ranks} with score {scores[i][j]:.3f}: {text(found, j)}"
            )
        return "\n".join(lines)

    picks = {"correct": [], "hard": [], "missed": []}
    for i in order:
        r = pessimistic_rank(scores[i], true[i])
        if r is None:
            continue
        if r == 1 and len(picks["correct"]) < per_kind:
            picks["correct"].append(i)
        elif (
            r > 1
            and P.failure_kind(scores[i], true[i], hard[i]) == "hard_negative_first"
            and len(picks["hard"]) < per_kind
        ):
            picks["hard"].append(i)
        if r > 3 and len(picks["missed"]) < per_kind:
            picks["missed"].append(i)
    out = [
        f"### Worked examples: {VARIANT_LABELS[variant]}, split `{split}`",
        "",
        "Selection rule: the first queries (by report id) in each group. Scores are cosine similarities (0 to 1), **not probabilities**. "
        "All reports are synthetic.",
        "",
    ]
    for key, title in (
        ("correct", "Correctly ranked: the true match is first"),
        ("hard", "Look-alikes that fooled the matcher: a hard negative ranked above the true match"),
        ("missed", "Missed: the true match is not even in the top 3"),
    ):
        out.append(f"#### {title}")
        out.append("" if picks[key] else "*(no such query in this split)*")
        out.extend(show(i, key) + "\n" for i in picks[key])
    return "\n".join(out)


def build_results_md(
    *, config: dict, validation: dict, test: dict | None, examples: dict[str, str], latency: dict | None
) -> str:
    c = config
    md = [
        "# Phase 8 baseline results (synthetic data only)",
        "",
        "> **Read this first.** Every number here was measured on the SYNTHETIC dataset `synthetic_v1`. Synthetic text is cleaner and more "
        "repetitive than real student writing, so these results show that the method and code work and how the variants compare on "
        "controlled data. **They do not show how the system would perform on real campus reports.** Similarity scores are not probabilities.",
        "",
        "## Protocol",
        "",
        f"- Dataset: `{c['dataset']['file']}` (SHA-256 `{c['dataset']['sha256'][:16]}...`). Splits used as assigned in Phase 7.",
        "- A query is a lost report; candidates are the found reports of the same split; a true match shares the `item_group_id`.",
        "- Text = title + description only. TF-IDF vocabulary and IDF learned from the **train** split only.",
        f"- Date window learned from train matching pairs: found {c['date_window']['min_lag']} to {c['date_window']['max_lag']} days after the loss "
        f"({c['date_window']['n_training_matches']} training matches).",
        f"- Location bonus {c['location_weight']} chosen on **validation** MRR from {c['location_weight_grid']}; thresholds chosen on **validation** pairs (best F1).",
        "- The test split was evaluated once, after everything above was frozen.",
        "",
        "## Metrics in plain language",
        "",
        "- **Top-1 accuracy**: how often the best-scored candidate is a true match.",
        "- **Recall@3**: how often a true match is among the 3 best-scored candidates.",
        "- **MRR**: average of 1/rank of the best true match (1.0 = always first).",
        "- Only queries that have a true match count in these three. Ties between a wrong candidate and the true match count against the matcher.",
        "- **Precision / recall / F1 (pairs)**: if every pair scoring at least tau is called a match, how many called matches are right (precision) and how many real matches are found (recall).",
        "- The 95% interval resamples whole look-alike families, because queries from one family are not independent.",
        "",
    ]
    for title, res in (
        ("Validation split (used to make choices)", validation),
        ("Test split (final, evaluated once)", test),
    ):
        if res is None:
            continue
        md += [
            f"## {title}",
            "",
            f"{res['n_queries']} lost reports as queries, {res['n_candidates']} candidate found reports.",
            "",
            "### Ranking",
            "",
            ranking_table(res),
            "",
            "### Yes/no decision on every lost x found pair",
            "",
            threshold_table(res),
            "",
            "### Suggesting the best candidate per query",
            "",
            suggestion_table(res),
            "",
            "### What the best-scored wrong candidate was (for queries with a match)",
            "",
            failure_table(res),
            "",
            "### Top-1 accuracy by how complete the lost report is (B1 text only)",
            "",
            completeness_table(res),
            "",
        ]
        main = res["variants"][P.MAIN_VARIANT]["threshold"]
        md += [
            f"Confusion matrix for B1 at tau = {main['tau']:.3f} ({main['confusion_matrix_layout']}): `{main['confusion_matrix']}`",
            "",
            "Classification report for the same decision:",
            "",
            "```",
            main["classification_report"].rstrip(),
            "```",
            "",
        ]
    if latency:
        md += [
            "## Latency",
            "",
            f"{latency['what']}. Pool of {latency['pool_size']} candidates, {latency['measurements']} measurements: "
            f"median {latency['median_ms']} ms, 95th percentile {latency['p95_ms']} ms. {latency['note']}.",
            "",
        ]
    for name, text in examples.items():
        md += [text, ""]
    return "\n".join(md) + "\n"
