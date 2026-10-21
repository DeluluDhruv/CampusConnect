"""Two transparent ways to score how alike two reports are, using ONLY their text.

1. KeywordOverlapMatcher: the simplest idea. Count shared meaningful words (Jaccard overlap).
2. TfidfMatcher: TF-IDF + cosine similarity.

TF-IDF in plain language
  * Turn each text into a list of numbers, one number per word in a vocabulary.
  * A word's number is bigger when it appears more in THIS text (term frequency, "TF")
    and smaller when it appears in MANY texts (inverse document frequency, "IDF").
    So "calculator" (in many reports) counts for little, while "fx 991" or "cracked" (rare) count for a lot.
  * Then every text is scaled to length 1.

Cosine similarity in plain language
  * Two such lists of numbers are two arrows. The cosine of the angle between the arrows is the similarity.
  * Because the arrows have length 1 it equals the simple dot product. It is 0 when the texts share no word the
    vocabulary knows, and 1 when they use exactly the same words with the same weights.
  * IT IS A SIMILARITY SCORE, NOT A PROBABILITY. 0.6 does not mean "60% likely to be the same item".

"Fitting" means learning the vocabulary and the IDF numbers from some texts. We fit ONLY on the training split, then
use those fixed numbers to compare validation/test texts. Words that never appeared in training are ignored.
"""
from collections.abc import Sequence

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer

from ml.text import keyword_tokens, normalize_text


def _check_texts(texts, name: str) -> list[str]:
    if isinstance(texts, str) or not isinstance(texts, Sequence):
        raise TypeError(f"{name} must be a list of strings, not {type(texts).__name__}")
    for t in texts:
        if not isinstance(t, str):
            raise TypeError(f"{name} must contain only strings (use '' for a missing text), got {type(t).__name__}")
    return list(texts)


class KeywordOverlapMatcher:
    """Baseline B0: score = shared meaningful words / all distinct meaningful words in either text (Jaccard)."""

    name = "keyword_overlap"

    def fit(self, documents: Sequence[str]) -> "KeywordOverlapMatcher":
        _check_texts(documents, "documents")  # nothing to learn: kept so every matcher has the same interface
        return self

    def similarity(self, query_docs: Sequence[str], candidate_docs: Sequence[str]) -> np.ndarray:
        """Matrix of shape (number of queries, number of candidates) with values between 0 and 1."""
        q = [keyword_tokens(d) for d in _check_texts(query_docs, "query_docs")]
        c = [keyword_tokens(d) for d in _check_texts(candidate_docs, "candidate_docs")]
        out = np.zeros((len(q), len(c)))
        for i, a in enumerate(q):
            for j, b in enumerate(c):
                union = len(a | b)
                out[i, j] = len(a & b) / union if union else 0.0   # two empty texts share nothing: 0, never a crash
        return out

    def explain(self, query_doc: str, candidate_doc: str, top_n: int = 5) -> list[tuple[str, float]]:
        shared = sorted(keyword_tokens(query_doc) & keyword_tokens(candidate_doc))
        return [(w, 1.0) for w in shared[:top_n]]


class TfidfMatcher:
    """Baseline B1: TF-IDF vectors + cosine similarity, vocabulary and IDF learned from training texts only."""

    name = "tfidf_cosine"

    def __init__(self, *, ngram_range: tuple[int, int] = (1, 1), sublinear_tf: bool = False):
        # Settings are plain defaults on purpose: single words, raw counts, scikit-learn's standard smoothed IDF.
        # No stop-word list (IDF already makes common words matter little), no minimum frequency, no boosts.
        self.settings = {"ngram_range": list(ngram_range), "sublinear_tf": sublinear_tf, "stop_words": None,
                         "idf": "smooth (scikit-learn default)", "norm": "l2", "tokens": "words of 2+ letters/digits after normalisation"}
        self._vectorizer = TfidfVectorizer(
            preprocessor=normalize_text, lowercase=False, stop_words=None, ngram_range=ngram_range, sublinear_tf=sublinear_tf,
            use_idf=True, smooth_idf=True, norm="l2", dtype=np.float64,
        )
        self._fitted = False

    # -- learning --------------------------------------------------------------------------------------------
    def fit(self, documents: Sequence[str]) -> "TfidfMatcher":
        """Learn the vocabulary and IDF weights from these texts (use TRAINING texts only)."""
        docs = _check_texts(documents, "documents")
        if not docs:
            raise ValueError("cannot fit on an empty list of documents")
        try:
            self._vectorizer.fit(docs)
        except ValueError as exc:  # scikit-learn: "empty vocabulary" when no text contains any word
            raise ValueError("the training documents contain no usable words") from exc
        self._fitted = True
        return self

    @property
    def vocabulary(self) -> dict[str, int]:
        self._require_fit()
        return dict(self._vectorizer.vocabulary_)

    def _require_fit(self) -> None:
        if not self._fitted:
            raise RuntimeError("call fit() with training texts before using the matcher")

    # -- using ----------------------------------------------------------------------------------------------
    def transform(self, documents: Sequence[str]) -> sparse.csr_matrix:
        """Texts -> TF-IDF rows of length 1 (a row is all zeros when none of its words is in the vocabulary)."""
        self._require_fit()
        return self._vectorizer.transform(_check_texts(documents, "documents")).tocsr()

    def similarity(self, query_docs: Sequence[str], candidate_docs: Sequence[str]) -> np.ndarray:
        """Cosine similarity matrix (queries x candidates). Rows have length 1, so this is just a dot product."""
        q, c = self.transform(query_docs), self.transform(candidate_docs)
        return np.asarray((q @ c.T).todense())

    def explain(self, query_doc: str, candidate_doc: str, top_n: int = 5) -> list[tuple[str, float]]:
        """Which shared words made the score. Each word adds (its weight in the query x its weight in the candidate);
        these contributions add up exactly to the cosine similarity."""
        self._require_fit()
        q, c = self.transform([query_doc]), self.transform([candidate_doc])
        product = q.multiply(c).tocoo()
        terms = self._vectorizer.get_feature_names_out()
        contributions = sorted(((terms[j], float(v)) for j, v in zip(product.col, product.data)), key=lambda t: (-t[1], t[0]))
        return contributions[:top_n]


def rank_candidates(scores_row: np.ndarray, candidate_ids: Sequence) -> list[tuple]:
    """Order candidates from most to least similar. Returns [(candidate_id, score)].

    Candidates with equal scores are ordered by id, ONLY so that the output is stable. Evaluation never relies on
    this order for tied scores (see metrics.pessimistic_rank): ties always count against the matcher.
    """
    if len(scores_row) != len(candidate_ids):
        raise ValueError("one score is needed for every candidate")
    order = sorted(range(len(candidate_ids)), key=lambda i: (-float(scores_row[i]), str(candidate_ids[i])))
    return [(candidate_ids[i], float(scores_row[i])) for i in order]
