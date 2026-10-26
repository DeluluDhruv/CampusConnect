import numpy as np

import semantic_protocol as S
from ml.matcher import rank_candidates

P = S.P
L = S.LABELS
pct = lambda x: f"{100 * x:.1f}%"

PROBES = [
    ("dark wallet with a silver emblem", "black leather purse with a metallic logo", "paraphrase (your example)"),
    ("lost my blue earphones", "found a blue headset", "paraphrase"),
    ("charger", "power adapter", "paraphrase"),
    ("grey hoodie", "grey sweatshirt", "paraphrase"),
    ("dark wallet with a silver emblem", "red folding umbrella with a wooden handle", "unrelated"),
    ("blue calculator", "green water bottle", "unrelated"),
]


def ranking_table(result: dict) -> str:
    rows = [
        "| Variant | Queries | Top-1 accuracy | Recall@3 | MRR | 95% interval for Top-1 (by family) |",
        "|---|---|---|---|---|---|",
    ]
    for v, r in result["variants"].items():
        k = r["ranking"]
        lo, hi = k["confidence_95_by_family"]["top1_accuracy"]
        rows.append(
            f"| {L[v]} | {k['n_queries']} | {pct(k['top1_accuracy'])} | {pct(k['recall_at_3'])} | {k['mrr']:.3f} | {pct(lo)} to {pct(hi)} |"
        )
    return "\n".join(rows)


def threshold_table(result: dict) -> str:
    rows = [
        "| Variant | tau | Precision | Recall | F1 | TP | FP (hard / easy) | FN |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for v, r in result["variants"].items():
        t = r["threshold"]
        rows.append(
            f"| {L[v]} | {t['tau']:.3f} | {pct(t['precision'])} | {pct(t['recall'])} | {t['f1']:.3f} | {t['tp']} | "
            f"{t['fp']} ({t['false_positives_that_are_hard_negatives']} / {t['false_positives_that_are_easy_negatives']}) | {t['fn']} |"
        )
    return "\n".join(rows)


def suggestion_table(result: dict) -> str:
    rows = ["| Variant | Suggestions | Correct | Precision | Recall | False alarms |", "|---|---|---|---|---|---|"]
    for v, r in result["variants"].items():
        s = r["suggestion_decision"]
        rows.append(
            f"| {L[v]} | {s['suggestions_made']} | {s['correct_suggestions']} | {pct(s['precision'])} | {pct(s['recall'])} | {s['false_alarms']} of {s['queries_without_match']} |"
        )
    return "\n".join(rows)


def failure_table(result: dict) -> str:
    kinds = ["correct", "hard_negative_first", "easy_negative_first", "no_overlap_at_all"]
    rows = ["| Variant | " + " | ".join(kinds) + " |", "|---|" + "---|" * len(kinds)]
    for v, r in result["variants"].items():
        c = r["first_wrong_candidate_kinds"]
        rows.append(f"| {L[v]} | " + " | ".join(str(c.get(k, 0)) for k in kinds) + " |")
    return "\n".join(rows)


def completeness_table(result: dict) -> str:
    a, b = (
        result["variants"]["tfidf_text"]["top1_by_query_completeness"],
        result["variants"]["semantic_text"]["top1_by_query_completeness"],
    )
    rows = ["| Lost report is... | Queries | TF-IDF Top-1 | Embedding Top-1 |", "|---|---|---|---|"]
    for kind in a:
        rows.append(
            f"| {kind} | {a[kind]['n_queries']} | {pct(a[kind]['top1_accuracy'])} | {pct(b[kind]['top1_accuracy'])} |"
        )
    return "\n".join(rows)


def paired_table(result: dict) -> str:
    rows = [
        "| Comparison (difference in per-query reciprocal rank) | Mean difference | 95% interval (by family) | First better / second better / tied | Clear? |",
        "|---|---|---|---|---|",
    ]
    for name, c in result["paired_mrr_comparisons"].items():
        a, b = name.split(" minus ")
        lo, hi = c["interval"]
        rows.append(
            f"| {L[a]} minus {L[b]} | {c['mean_difference']:+.3f} | {lo:+.3f} to {hi:+.3f} | {c['a_better']} / {c['b_better']} / {c['tied']} | "
            f"{'**yes**' if c['clear_difference'] else 'no clear difference'} |"
        )
    return "\n".join(rows)


def probes_table(matchers: dict, semantic) -> str:
    tfidf, sem = matchers["tfidf"], semantic
    rows = ["| Sentence A | Sentence B | Kind | TF-IDF cosine | Embedding cosine |", "|---|---|---|---|---|"]
    for a, b, kind in PROBES:
        t = tfidf.similarity([P.build_document(a, "")], [P.build_document(b, "")])[0, 0]
        e = sem.similarity([a], [b])[0, 0]
        rows.append(f"| {a} | {b} | {kind} | {t:.3f} | {e:.3f} |")
    return "\n".join(rows)


def _text(frame, i):
    t, d = frame["title"][i], frame["description"][i]
    return f"**{t}**" + (f" - {d}" if d else " - *(no description)*")


def examples(df, split, matchers, semantic, window, hybrid_weight, per_kind=3) -> str:
    lost, found = P.split_pool(df, split)
    true, hard = P.truth_matrices(lost, found)
    scores = S.variant_scores(
        S.text_scores(matchers, semantic, lost, found), lost, found, date_window=window, hybrid_weight=hybrid_weight
    )
    t1, s1 = scores["tfidf_text"], scores["semantic_text"]
    order = np.argsort(lost["report_id"].to_numpy())

    def label(i, j):
        return "TRUE MATCH" if true[i, j] else "hard negative" if hard[i, j] else "easy negative"

    def show(i, why):
        lines = [
            f"- **Query {lost['report_id'][i]}** ({why}; lost report is `{lost['completeness'][i]}`): {_text(lost, i)}"
        ]
        for name, sc in (("TF-IDF", t1), ("Embedding", s1)):
            ranked = rank_candidates(sc[i], list(range(len(found))))[:2]
            rank = P.pessimistic_rank(sc[i], true[i])
            parts = "; ".join(f"`{found['report_id'][j]}` {s:.2f} {label(i, j)}" for j, s in ranked)
            lines.append(f"  - {name}: true match ranked #{rank}. Top 2: {parts}")
        j = int(np.flatnonzero(true[i])[np.argmax(s1[i][true[i]])])
        lines.append(f"  - true match `{found['report_id'][j]}`: {_text(found, j)}")
        return "\n".join(lines)

    picks = {"helps": [], "tfidf": [], "both": []}
    for i in order:
        rt, rs = P.pessimistic_rank(t1[i], true[i]), P.pessimistic_rank(s1[i], true[i])
        if rt is None:
            continue
        if rs == 1 and rt > 1 and len(picks["helps"]) < per_kind:
            picks["helps"].append(i)
        elif rt == 1 and rs > 1 and len(picks["tfidf"]) < per_kind:
            picks["tfidf"].append(i)
        elif rt > 1 and rs > 1 and len(picks["both"]) < per_kind:
            picks["both"].append(i)
    out = [
        f"### Worked examples, split `{split}` (text only)",
        "",
        "Selection rule: the first queries (by report id) in each group, not hand-picked. Scores are cosine similarities, **not probabilities**. All reports are synthetic.",
        "",
    ]
    for key, title in (
        ("helps", "Where the embedding model helps: it ranks the true match first and TF-IDF does not"),
        ("tfidf", "Where TF-IDF does better: TF-IDF ranks the true match first and the embedding model does not"),
        ("both", "Where both fail: neither ranks the true match first"),
    ):
        out.append(f"#### {title}")
        out.append("" if picks[key] else "*(no such query in this split)*")
        out.extend(show(i, key) + "\n" for i in picks[key])
    return "\n".join(out)


def build_all(df, config, matchers, semantic, window) -> dict:
    w = config["hybrid_weight"]
    return {
        "probes": probes_table(matchers, semantic),
        "examples_validation": examples(df, "validation", matchers, semantic, window, w),
        "examples_test": examples(df, "test", matchers, semantic, window, w),
    }


def build_results_md(*, config, validation, test, resources, sections) -> str:
    c, comp = config, config["complementarity_on_validation"]
    m = c["semantic_model"]
    md = [
        "# Phase 9 results: TF-IDF vs sentence embeddings (synthetic data only)",
        "",
        "> **Read this first.** Every number was measured on the SYNTHETIC dataset `synthetic_v1`. Synthetic text is cleaner and more repetitive than "
        "real student writing, so these results **do not show how the system would perform on real campus reports**. Cosine scores are similarities, **not probabilities**; "
        "a high score does not prove two reports are the same object, and the model knows nothing about ownership.",
        "",
        "## Method",
        "",
        f"- **Model:** `{m['model_id']}` revision `{m['revision']}` (pretrained, used as published, **not trained or fine-tuned here**; CPU). Environment: "
        f"torch {c['environment']['torch']}, transformers {c['environment']['transformers']}, sentence-transformers {c['environment']['sentence_transformers']}, Python {c['environment']['python']}.",
        "- **How it compares texts:** each report (title + description) becomes a 384-number vector; two reports are compared by the cosine of the angle between their vectors.",
        f"- **Same protocol as Phase 8:** same dataset (SHA-256 `{c['dataset']['sha256'][:16]}...`), splits, queries, candidate pools, labels, metrics and tie rule. "
        "TF-IDF is fitted on the train split only. The TF-IDF rows below were checked to equal the Phase 8 results exactly.",
        f"- **Hybrid rule (fixed in advance):** build a hybrid only if, on validation, each method is right where the other is wrong at least {comp['required_each']} times. "
        f"Observed on validation: embedding right / TF-IDF wrong = {comp['semantic_right_tfidf_wrong']}; TF-IDF right / embedding wrong = {comp['tfidf_right_semantic_wrong']} "
        f"(both right {comp['both_right']}, both wrong {comp['both_wrong']}, {comp['n_queries_with_match']} queries). "
        + (
            f"Hybrid built; semantic weight {c['hybrid_weight']} chosen on validation MRR."
            if c["hybrid_built"]
            else "**Hybrid not built.**"
        ),
        "- **Decision rule (fixed in advance):** a method is called better or worse only if the paired 95% interval (resampling whole look-alike families) of the per-query MRR difference excludes 0 on the test split.",
        "",
        "## Illustration (not an evaluation)",
        "",
        "Six hand-written sentence pairs, **not** from the dataset, chosen to show the idea. They prove nothing about accuracy.",
        "",
        sections["probes"],
        "",
    ]
    for title, res in (
        ("Validation split (used to make choices)", validation),
        ("Test split (final, evaluated once)", test),
    ):
        md += [
            f"## {title}",
            "",
            f"{res['n_queries']} lost reports as queries, {res['n_candidates']} candidate found reports.",
            "",
            "### Ranking",
            "",
            ranking_table(res),
            "",
            "### Paired comparison on identical queries",
            "",
            paired_table(res),
            "",
            "### Yes/no decision on every lost x found pair",
            "",
            threshold_table(res),
            "",
            "### Suggesting the best candidate per query",
            "",
            suggestion_table(res),
            "",
            "### What the best-scored wrong candidate was (queries with a match)",
            "",
            failure_table(res),
            "",
            "### Top-1 accuracy by how complete the lost report is (text only)",
            "",
            completeness_table(res),
            "",
        ]
    rp = resources
    md += [
        "## Runtime and resources (this machine, CPU)",
        "",
        f"- Model load from the local cache: {rp['model_load_seconds_from_cache']} s. Encoding all {rp['encode_all_reports']['reports']} reports: {rp['encode_all_reports']['seconds']} s "
        f"({rp['encode_all_reports']['reports_per_second']} reports/s).",
        f"- One query against a pool of {rp['per_query_ms']['pool_size']} candidates (encode query, score, sort): median {rp['per_query_ms']['median_ms']} ms, "
        f"95th percentile {rp['per_query_ms']['p95_ms']} ms. TF-IDF for comparison: median {rp['tfidf_per_query_ms_for_comparison']['median_ms']} ms, "
        f"95th percentile {rp['tfidf_per_query_ms_for_comparison']['p95_ms']} ms.",
        f"- Model files on disk: {rp['model_cache_megabytes']} MB. Peak memory of this whole run (includes torch, the model and the evaluation): "
        f"{rp['peak_process_memory_mb_whole_run']} MB. {rp['note']}.",
        "",
    ]
    md += [sections["examples_validation"], "", sections["examples_test"], ""]
    return "\n".join(md) + "\n"
