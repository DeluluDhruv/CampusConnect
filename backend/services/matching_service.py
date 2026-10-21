"""Possible-match suggestions (Phase 10). Kept in its own service: the API route only calls it.

WHAT IT DOES
  For one of YOUR open reports, it looks at the public reports of the opposite type (lost <-> found) and ranks them by how
  similar their WORDING is, using the TF-IDF + cosine-similarity baseline evaluated in Phase 8 (docs/RESEARCH_PLAN.md section 9).
  Each suggestion comes with the main shared words that raised the score, so a person can judge it.

WHAT IT NEVER DOES
  * It never approves or rejects a claim, never changes a report's status and never writes anything. Humans and the claim
    process decide. (A test checks that suggesting leaves every record untouched.)
  * It never treats the score as a probability or as proof the two reports are the same object.
  * It never reads or returns private details: only title and description are compared, and only public fields come back.

WHY TF-IDF AND NOT THE SENTENCE-EMBEDDING MODEL
  Phase 9 found no clear difference between them (on synthetic data) and the embedding model adds PyTorch, a ~90 MB model, slower
  queries and no word-level explanation. TF-IDF is light, explainable and already evidenced, so it is the integrated choice.

HONEST DIFFERENCES FROM THE RESEARCH EXPERIMENT
  * In the experiment the TF-IDF vocabulary was learned from a training split. Here there is no training split, so it is
    learned from the texts being compared right now (your report plus the candidate reports). That uses only unlabeled public text.
  * No category gate, date window or location bonus is applied (they looked strong only because synthetic dates and categories are
    unrealistically clean). Same category / same location are shown as CONTEXT, not used in the score.
  * No score threshold is applied: the Phase 8 threshold was tuned on another corpus and does not transfer. We show the best few
    candidates that share at least one word, and say plainly that they may be wrong.
  * Never validated on real campus reports.
"""
from collections.abc import Callable

from core.errors import AppError
from ml.text import build_document
from services.report_service import NotYourReport, ReportNotFound, ReportStore

POOL_LIMIT = 500        # at most this many recent candidate reports are compared per request
DEFAULT_TOP_N = 3
MAX_TOP_N = 10
OPEN_STATUSES = ("open", "claim_pending")

NOTICE = ("These are possible matches, ranked by how similar the wording of the reports is. A similarity score is not a probability and does not "
          "prove that an item is yours. Suggestions never approve a claim or change any report: people decide. This feature is experimental and has not been validated on real campus reports.")
METHOD = {"name": "tfidf_cosine",
          "description": "TF-IDF word weights compared with cosine similarity (the Phase 8 baseline). The vocabulary is learned from the reports being compared.",
          "text_used": ["title", "description"],
          "not_used": ["category", "location", "date", "photos", "private details", "any score threshold"]}


class MatchingUnavailable(AppError):
    def __init__(self):
        super().__init__(503, "matching_unavailable", "Match suggestions are temporarily unavailable. Everything else still works.")


class ReportNotMatchable(AppError):
    def __init__(self):
        super().__init__(409, "report_not_matchable", "Suggestions are only available for open reports.")


def default_matcher_factory():
    """Create the TF-IDF matcher. Imported lazily so a missing scikit-learn disables ONLY suggestions, not the whole API."""
    try:
        from ml.matcher import TfidfMatcher
    except ImportError as exc:
        raise MatchingUnavailable() from exc
    return TfidfMatcher()


class MatchingService:
    def __init__(self, reports: ReportStore, *, matcher_factory: Callable = default_matcher_factory, pool_limit: int = POOL_LIMIT):
        self.reports, self._factory, self.pool_limit = reports, matcher_factory, pool_limit

    def suggest(self, user: dict, report_id: int, top_n: int = DEFAULT_TOP_N) -> dict:
        if not 1 <= top_n <= MAX_TOP_N:
            raise ValueError(f"top_n must be between 1 and {MAX_TOP_N}")
        row = self.reports.get(report_id)
        if row is None or (row["status"] == "closed" and row["user_id"] != user["id"]):
            raise ReportNotFound()
        if row["user_id"] != user["id"]:
            raise NotYourReport()          # suggestions are for the person who made the report
        if row["status"] not in OPEN_STATUSES:
            raise ReportNotMatchable()

        out = {"report": {"id": row["id"], "title": row["title"], "report_type": row["report_type"]}, "suggestions": [],
               "candidates_considered": 0, "method": METHOD, "notice": NOTICE}
        opposite = "found" if row["report_type"] == "lost" else "lost"
        candidates = self.reports.list_candidates(report_type=opposite, exclude_user_id=user["id"], limit=self.pool_limit)
        out["candidates_considered"] = len(candidates)
        query_doc = build_document(row["title"], row.get("description"))
        if not candidates or not query_doc:
            return out                      # nothing to compare: an empty list, never an error

        docs = [build_document(c["title"], c.get("description")) for c in candidates]
        matcher = self._factory()           # may raise MatchingUnavailable
        try:
            matcher.fit([query_doc] + docs)
        except ValueError:                  # no usable words anywhere: nothing can be compared
            return out
        scores = matcher.similarity([query_doc], docs)[0]
        order = sorted(range(len(candidates)), key=lambda i: (-float(scores[i]), candidates[i]["id"]))
        for i in order:
            if len(out["suggestions"]) >= top_n or scores[i] <= 0:
                break
            c = candidates[i]
            out["suggestions"].append({
                "id": c["id"], "report_type": c["report_type"], "title": c["title"], "category": c["category"], "location": c["location"],
                "event_date": c["event_date"], "status": c["status"], "has_photo": bool(c.get("photo_path")),
                "similarity": round(float(scores[i]), 3),
                "shared_terms": [{"term": t, "contribution": round(v, 3)} for t, v in matcher.explain(query_doc, docs[i], 3)],
                "same_category": c["category"] == row["category"], "same_location": c["location"] == row["location"],
            })
        return out
