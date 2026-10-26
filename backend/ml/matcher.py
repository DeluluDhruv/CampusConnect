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
    name = "keyword_overlap"

    def fit(self, documents: Sequence[str]) -> "KeywordOverlapMatcher":
        _check_texts(documents, "documents")
        return self

    def similarity(self, query_docs: Sequence[str], candidate_docs: Sequence[str]) -> np.ndarray:
        q = [keyword_tokens(d) for d in _check_texts(query_docs, "query_docs")]
        c = [keyword_tokens(d) for d in _check_texts(candidate_docs, "candidate_docs")]
        out = np.zeros((len(q), len(c)))
        for i, a in enumerate(q):
            for j, b in enumerate(c):
                union = len(a | b)
                out[i, j] = len(a & b) / union if union else 0.0
        return out

    def explain(self, query_doc: str, candidate_doc: str, top_n: int = 5) -> list[tuple[str, float]]:
        shared = sorted(keyword_tokens(query_doc) & keyword_tokens(candidate_doc))
        return [(w, 1.0) for w in shared[:top_n]]


class TfidfMatcher:
    name = "tfidf_cosine"

    def __init__(self, *, ngram_range: tuple[int, int] = (1, 1), sublinear_tf: bool = False):
        self.settings = {
            "ngram_range": list(ngram_range),
            "sublinear_tf": sublinear_tf,
            "stop_words": None,
            "idf": "smooth (scikit-learn default)",
            "norm": "l2",
            "tokens": "words of 2+ letters/digits after normalisation",
        }
        self._vectorizer = TfidfVectorizer(
            preprocessor=normalize_text,
            lowercase=False,
            stop_words=None,
            ngram_range=ngram_range,
            sublinear_tf=sublinear_tf,
            use_idf=True,
            smooth_idf=True,
            norm="l2",
            dtype=np.float64,
        )
        self._fitted = False

    def fit(self, documents: Sequence[str]) -> "TfidfMatcher":
        docs = _check_texts(documents, "documents")
        if not docs:
            raise ValueError("cannot fit on an empty list of documents")
        try:
            self._vectorizer.fit(docs)
        except ValueError as exc:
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

    def transform(self, documents: Sequence[str]) -> sparse.csr_matrix:
        self._require_fit()
        return self._vectorizer.transform(_check_texts(documents, "documents")).tocsr()

    def similarity(self, query_docs: Sequence[str], candidate_docs: Sequence[str]) -> np.ndarray:
        q, c = self.transform(query_docs), self.transform(candidate_docs)
        return np.asarray((q @ c.T).todense())

    def explain(self, query_doc: str, candidate_doc: str, top_n: int = 5) -> list[tuple[str, float]]:
        self._require_fit()
        q, c = self.transform([query_doc]), self.transform([candidate_doc])
        product = q.multiply(c).tocoo()
        terms = self._vectorizer.get_feature_names_out()
        contributions = sorted(
            ((terms[j], float(v)) for j, v in zip(product.col, product.data)), key=lambda t: (-t[1], t[0])
        )
        return contributions[:top_n]


def rank_candidates(scores_row: np.ndarray, candidate_ids: Sequence) -> list[tuple]:
    if len(scores_row) != len(candidate_ids):
        raise ValueError("one score is needed for every candidate")
    order = sorted(range(len(candidate_ids)), key=lambda i: (-float(scores_row[i]), str(candidate_ids[i])))
    return [(candidate_ids[i], float(scores_row[i])) for i in order]
