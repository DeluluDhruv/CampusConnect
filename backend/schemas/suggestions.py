"""Shapes of the match-suggestion response. A suggestion is a SIMILARITY HINT, never proof of ownership."""
from datetime import date

from pydantic import BaseModel


class SharedTerm(BaseModel):
    term: str
    contribution: float   # how much this shared word added to the similarity score


class Suggestion(BaseModel):
    id: int
    report_type: str
    title: str
    category: str
    location: str
    event_date: date
    status: str
    has_photo: bool
    similarity: float            # cosine similarity of the wording, 0 to 1. NOT a probability
    shared_terms: list[SharedTerm]   # the main shared words behind the score (the explanation)
    same_category: bool          # context only: not used in the score
    same_location: bool          # context only: not used in the score


class SuggestionSource(BaseModel):
    id: int
    title: str
    report_type: str


class MethodInfo(BaseModel):
    name: str
    description: str
    text_used: list[str]
    not_used: list[str]


class SuggestionsData(BaseModel):
    report: SuggestionSource
    suggestions: list[Suggestion]
    candidates_considered: int
    method: MethodInfo
    notice: str


class SuggestionsResponse(BaseModel):
    ok: bool
    data: SuggestionsData
