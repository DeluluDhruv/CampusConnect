from collections.abc import Callable

from core.errors import AppError
from ml.text import build_document
from services.report_service import NotYourReport, ReportNotFound, ReportStore

POOL_LIMIT = 500
DEFAULT_TOP_N = 3
MAX_TOP_N = 10
OPEN_STATUSES = ("open", "claim_pending")

NOTICE = (
    "These are possible matches, ranked by how similar the wording of the reports is. "
    "A similarity score is not a probability and does not prove that an item is yours. "
    "Suggestions never approve a claim or change any report: people decide. "
    "This feature is experimental and has not been validated on real campus reports."
)
METHOD = {
    "name": "tfidf_cosine",
    "description": (
        "TF-IDF word weights compared with cosine similarity (the Phase 8 baseline). "
        "The vocabulary is learned from the reports being compared."
    ),
    "text_used": ["title", "description"],
    "not_used": ["category", "location", "date", "photos", "private details", "any score threshold"],
}


class MatchingUnavailable(AppError):
    def __init__(self):
        super().__init__(
            503, "matching_unavailable", "Match suggestions are temporarily unavailable. Everything else still works."
        )


class ReportNotMatchable(AppError):
    def __init__(self):
        super().__init__(409, "report_not_matchable", "Suggestions are only available for open reports.")


def default_matcher_factory():
    try:
        from ml.matcher import TfidfMatcher
    except ImportError as exc:
        raise MatchingUnavailable() from exc
    return TfidfMatcher()


class MatchingService:
    def __init__(
        self, reports: ReportStore, *, matcher_factory: Callable = default_matcher_factory, pool_limit: int = POOL_LIMIT
    ):
        self.reports, self._factory, self.pool_limit = reports, matcher_factory, pool_limit

    def suggest(self, user: dict, report_id: int, top_n: int = DEFAULT_TOP_N) -> dict:
        if not 1 <= top_n <= MAX_TOP_N:
            raise ValueError(f"top_n must be between 1 and {MAX_TOP_N}")
        row = self.reports.get(report_id)
        if row is None or (row["status"] == "closed" and row["user_id"] != user["id"]):
            raise ReportNotFound()
        if row["user_id"] != user["id"]:
            raise NotYourReport()
        if row["status"] not in OPEN_STATUSES:
            raise ReportNotMatchable()

        out = {
            "report": {"id": row["id"], "title": row["title"], "report_type": row["report_type"]},
            "suggestions": [],
            "candidates_considered": 0,
            "method": METHOD,
            "notice": NOTICE,
        }
        opposite = "found" if row["report_type"] == "lost" else "lost"
        candidates = self.reports.list_candidates(
            report_type=opposite, exclude_user_id=user["id"], limit=self.pool_limit
        )
        out["candidates_considered"] = len(candidates)
        query_doc = build_document(row["title"], row.get("description"))
        if not candidates or not query_doc:
            return out

        docs = [build_document(c["title"], c.get("description")) for c in candidates]
        matcher = self._factory()
        try:
            matcher.fit([query_doc] + docs)
        except ValueError:
            return out
        scores = matcher.similarity([query_doc], docs)[0]
        order = sorted(range(len(candidates)), key=lambda i: (-float(scores[i]), candidates[i]["id"]))
        for i in order:
            if len(out["suggestions"]) >= top_n or scores[i] <= 0:
                break
            c = candidates[i]
            out["suggestions"].append(
                {
                    "id": c["id"],
                    "report_type": c["report_type"],
                    "title": c["title"],
                    "category": c["category"],
                    "location": c["location"],
                    "event_date": c["event_date"],
                    "status": c["status"],
                    "has_photo": bool(c.get("photo_path")),
                    "similarity": round(float(scores[i]), 3),
                    "shared_terms": [
                        {"term": t, "contribution": round(v, 3)} for t, v in matcher.explain(query_doc, docs[i], 3)
                    ],
                    "same_category": c["category"] == row["category"],
                    "same_location": c["location"] == row["location"],
                }
            )
        return out
