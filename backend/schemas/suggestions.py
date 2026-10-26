from datetime import date

from pydantic import BaseModel


class SharedTerm(BaseModel):
    term: str
    contribution: float


class Suggestion(BaseModel):
    id: int
    report_type: str
    title: str
    category: str
    location: str
    event_date: date
    status: str
    has_photo: bool
    similarity: float
    shared_terms: list[SharedTerm]
    same_category: bool
    same_location: bool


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
