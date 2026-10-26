from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np

MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
EMBEDDING_DIM = 384
MIN_SCORE = -0.999


class ModelUnavailable(RuntimeError): ...


def default_model_factory(model_id: str, revision: str, cache_dir: Path | None, local_files_only: bool):
    import os

    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(
        model_id,
        revision=revision,
        device="cpu",
        cache_folder=str(cache_dir) if cache_dir else None,
        local_files_only=local_files_only,
    )


class SentenceEmbeddingMatcher:
    name = "sentence_embedding_cosine"

    def __init__(
        self,
        *,
        model_id: str = MODEL_ID,
        revision: str = MODEL_REVISION,
        cache_dir: Path | None = None,
        batch_size: int = 32,
        local_files_only: bool = False,
        model_factory: Callable = default_model_factory,
    ):
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        self.model_id, self.revision, self.cache_dir = model_id, revision, cache_dir
        self.batch_size, self.local_files_only, self._factory = batch_size, local_files_only, model_factory
        self._model = None

    @property
    def settings(self) -> dict:
        return {
            "model_id": self.model_id,
            "revision": self.revision,
            "device": "cpu",
            "batch_size": self.batch_size,
            "vectors": "L2-normalised, so cosine similarity = dot product",
            "empty_text": "zero vector (similarity 0)",
            "score_clip": [MIN_SCORE, 1.0],
            "pretrained_only": True,
            "trained_or_fine_tuned_here": False,
        }

    def load(self):
        if self._model is not None:
            return self._model
        try:
            self._model = self._factory(self.model_id, self.revision, self.cache_dir, self.local_files_only)
        except ImportError as exc:
            raise ModelUnavailable(
                "sentence-transformers/torch are not installed. Run: pip install -r backend/requirements-semantic.txt. "
                "The TF-IDF baseline works without them."
            ) from exc
        except Exception as exc:
            raise ModelUnavailable(
                f"could not load the model {self.model_id!r} ({type(exc).__name__}). If you are offline, download it once "
                "while online; the TF-IDF baseline does not need it."
            ) from exc
        return self._model

    def fit(self, documents: Sequence[str]) -> "SentenceEmbeddingMatcher":
        _check_texts(documents, "documents")
        return self

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        texts = _check_texts(texts, "texts")
        out = np.zeros((len(texts), EMBEDDING_DIM), dtype=np.float32)
        keep = [i for i, t in enumerate(texts) if t.strip()]
        if keep:
            model = self.load()
            vectors = model.encode(
                [texts[i] for i in keep],
                batch_size=self.batch_size,
                convert_to_numpy=True,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            vectors = np.asarray(vectors, dtype=np.float32)
            if vectors.ndim != 2 or vectors.shape[0] != len(keep):
                raise ModelUnavailable("the model returned embeddings in an unexpected shape")
            out = np.zeros((len(texts), vectors.shape[1]), dtype=np.float32)
            out[keep] = vectors
        return out

    def similarity(self, query_docs: Sequence[str], candidate_docs: Sequence[str]) -> np.ndarray:
        q, c = self.encode(query_docs), self.encode(candidate_docs)
        return np.clip(q.astype(np.float64) @ c.astype(np.float64).T, MIN_SCORE, 1.0)


def _check_texts(texts, name: str) -> list[str]:
    if isinstance(texts, str) or not isinstance(texts, Sequence):
        raise TypeError(f"{name} must be a list of strings, not {type(texts).__name__}")
    for t in texts:
        if not isinstance(t, str):
            raise TypeError(f"{name} must contain only strings (use '' for a missing text), got {type(t).__name__}")
    return list(texts)
