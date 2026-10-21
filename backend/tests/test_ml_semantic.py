"""Tests for the sentence-embedding matcher and the paired comparison helper.

TWO KINDS OF TEST LIVE HERE, clearly separated:
  * MOCKED tests use a tiny fake "model" (below) so they run instantly and offline. They prove OUR code is right (shapes,
    empty text, ranking, error handling, caching of the load). They say nothing about the real model's quality.
  * REAL-MODEL tests (class TestRealModel) load the actual downloaded model. They are skipped automatically if the optional
    packages or the cached model are not available (install: pip install -r requirements-semantic.txt).
"""
import hashlib
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")

from ml.matcher import rank_candidates  # noqa: E402
from ml.metrics import paired_cluster_bootstrap_difference  # noqa: E402
from ml.semantic import (  # noqa: E402
    EMBEDDING_DIM, MIN_SCORE, MODEL_ID, MODEL_REVISION, ModelUnavailable, SentenceEmbeddingMatcher,
)
from ml.signals import GATED  # noqa: E402
from ml.text import build_embedding_text  # noqa: E402

DIM = EMBEDDING_DIM
# Words the fake model treats as having the same meaning (so we can test that "synonyms" end up close together).
SYNONYMS = {"purse": "wallet", "dark": "black", "logo": "emblem", "headset": "headphones", "metallic": "silver"}


class FakeModel:
    """MOCK. Gives every word a fixed pseudo-random direction (synonyms share one) and averages the words of a text."""

    def __init__(self):
        self.calls = []

    @staticmethod
    def _word_vector(word: str) -> np.ndarray:
        word = SYNONYMS.get(word, word)
        seed = int(hashlib.sha256(word.encode()).hexdigest()[:8], 16)
        return np.random.default_rng(seed).normal(size=DIM)

    def encode(self, texts, batch_size, convert_to_numpy, normalize_embeddings, show_progress_bar):
        self.calls.append(list(texts))
        rows = []
        for t in texts:
            words = [w for w in t.lower().replace(".", " ").replace(",", " ").split() if w]
            v = sum((self._word_vector(w) for w in words), np.zeros(DIM)) if words else np.ones(DIM)
            rows.append(v / np.linalg.norm(v))
        return np.asarray(rows, dtype=np.float32)


def make(model=None, **kwargs):
    model = model or FakeModel()
    return SentenceEmbeddingMatcher(model_factory=lambda *a: model, **kwargs), model


# ---------------------------------------------------------------- embedding text (consistent preprocessing)
@pytest.mark.parametrize("title,description,expected", [
    ("Black wallet", "Has a silver logo.", "Black wallet. Has a silver logo."),
    ("Black wallet.", "Has a logo.", "Black wallet. Has a logo."),         # no double full stop
    ("  Black   wallet ", "  with\ta   logo ", "Black wallet. with a logo"),   # spaces trimmed, case and punctuation kept
    ("Black wallet", "", "Black wallet"), ("Black wallet", None, "Black wallet"), ("Black wallet", float("nan"), "Black wallet"),
    ("", "only a description", "only a description"), ("", None, ""), (None, None, ""),
])
def test_build_embedding_text(title, description, expected):
    assert build_embedding_text(title, description) == expected


def test_embedding_text_keeps_case_and_word_order_unlike_tfidf_text():
    from ml.text import build_document
    assert build_embedding_text("Black Wallet", "Lost near the Library!") == "Black Wallet. Lost near the Library!"
    assert build_document("Black Wallet", "Lost near the Library!") == "black wallet lost near the library"


def test_embedding_text_is_deterministic_and_uses_only_the_two_fields():
    assert build_embedding_text("A", "B") == build_embedding_text("A", "B") == "A. B"


# ---------------------------------------------------------------- the matcher with a MOCK model
def test_model_is_loaded_lazily_and_only_once():
    loads = []
    matcher = SentenceEmbeddingMatcher(model_factory=lambda *a: loads.append(a) or FakeModel())
    assert loads == []                                       # constructing does not load anything
    matcher.encode(["a wallet"])
    matcher.encode(["a purse"])
    assert len(loads) == 1 and loads[0][0] == MODEL_ID and loads[0][1] == MODEL_REVISION


def test_the_pinned_model_identifier_is_documented():
    assert MODEL_ID == "sentence-transformers/all-MiniLM-L6-v2" and len(MODEL_REVISION) == 40 and set(MODEL_REVISION) <= set("0123456789abcdef")
    s = SentenceEmbeddingMatcher().settings
    assert s["pretrained_only"] is True and s["trained_or_fine_tuned_here"] is False and s["revision"] == MODEL_REVISION


def test_embeddings_have_the_expected_shape_and_unit_length():
    matcher, _ = make()
    v = matcher.encode(["black wallet", "red umbrella", "grey hoodie"])
    assert v.shape == (3, DIM) and v.dtype == np.float32
    assert np.allclose(np.linalg.norm(v, axis=1), 1.0, atol=1e-5)


def test_empty_and_blank_texts_become_zero_vectors_and_never_reach_the_model():
    matcher, model = make()
    v = matcher.encode(["", "   ", "black wallet", "\n"])
    assert not v[[0, 1, 3]].any() and v[2].any()
    assert model.calls == [["black wallet"]]                 # only the non-empty text was sent to the model


def test_all_empty_input_needs_no_model_at_all():
    loads = []
    matcher = SentenceEmbeddingMatcher(model_factory=lambda *a: loads.append(1) or FakeModel())
    assert matcher.encode(["", " "]).shape[0] == 2 and loads == []
    assert matcher.encode([]).shape[0] == 0


def test_similarity_values_and_shape():
    matcher, _ = make()
    s = matcher.similarity(["black wallet"], ["black wallet", "red umbrella", "grey hoodie"])
    assert s.shape == (1, 3) and s.dtype == np.float64
    assert s[0, 0] == pytest.approx(1.0, abs=1e-5) and (s <= 1.0).all() and (s >= MIN_SCORE).all()


def test_similarity_is_symmetric():
    matcher, _ = make()
    a, b = ["dark wallet with a logo"], ["black purse"]
    assert matcher.similarity(a, b)[0, 0] == pytest.approx(matcher.similarity(b, a)[0, 0])


def test_synonyms_score_higher_than_unrelated_words_in_the_mock():
    """This checks our plumbing preserves similarity ordering. With the REAL model the same idea is tested below."""
    matcher, _ = make()
    s = matcher.similarity(["dark wallet with a silver emblem"], ["black purse with a metallic logo", "red folding umbrella"])
    assert s[0, 0] > s[0, 1] + 0.3


def test_empty_text_has_similarity_zero_with_everything():
    matcher, _ = make()
    s = matcher.similarity(["", "black wallet"], ["", "black wallet"])
    assert s[0].tolist() == [0.0, 0.0] and s[1, 0] == 0.0 and s[1, 1] == pytest.approx(1.0, abs=1e-5)


def test_scores_stay_above_the_gate_sentinel():
    class Opposite(FakeModel):
        def encode(self, texts, **kw):
            out = np.zeros((len(texts), DIM), dtype=np.float32)
            out[:, 0] = [1.0 if "a" in t else -1.0 for t in texts]
            return out
    matcher, _ = make(Opposite())
    s = matcher.similarity(["a"], ["zzz"])                  # exactly opposite vectors: cosine = -1
    assert s[0, 0] == MIN_SCORE and s[0, 0] > GATED


def test_ranking_with_embeddings_puts_the_synonym_candidate_first():
    matcher, _ = make()
    candidates = ["red folding umbrella", "black purse with a metallic logo", "grey hoodie"]
    scores = matcher.similarity(["dark wallet with a silver emblem"], candidates)[0]
    assert rank_candidates(scores, ["umbrella", "purse", "hoodie"])[0][0] == "purse"


def test_encoding_is_reproducible_for_the_same_input():
    matcher, _ = make()
    assert (matcher.encode(["black wallet", "x y"]) == matcher.encode(["black wallet", "x y"])).all()


def test_batching_does_not_change_results():
    one, _ = make(batch_size=1)
    many, _ = make(batch_size=64)
    texts = ["black wallet", "red umbrella", "grey hoodie"]
    assert (one.encode(texts) == many.encode(texts)).all()


# ---------------------------------------------------------------- invalid input and model-loading failures
def test_invalid_inputs_are_rejected_clearly():
    matcher, _ = make()
    with pytest.raises(TypeError):
        matcher.encode("not a list")
    with pytest.raises(TypeError, match="only strings"):
        matcher.encode(["fine", None])
    with pytest.raises(TypeError):
        matcher.similarity(["a"], [3])
    with pytest.raises(ValueError, match="batch_size"):
        SentenceEmbeddingMatcher(batch_size=0)


def test_fit_is_a_harmless_no_op_that_still_checks_input():
    matcher, model = make()
    assert matcher.fit(["anything", ""]) is matcher and model.calls == []
    with pytest.raises(TypeError):
        matcher.fit(None)


def test_missing_packages_give_a_helpful_message():
    def boom(*a):
        raise ImportError("No module named 'sentence_transformers'")
    with pytest.raises(ModelUnavailable, match="requirements-semantic.txt"):
        SentenceEmbeddingMatcher(model_factory=boom).encode(["x"])


@pytest.mark.parametrize("error", [OSError("no internet"), RuntimeError("corrupt weights"), ValueError("bad revision")])
def test_other_load_failures_become_model_unavailable_with_a_fallback_hint(error):
    def boom(*a):
        raise error
    with pytest.raises(ModelUnavailable) as err:
        SentenceEmbeddingMatcher(model_factory=boom).encode(["x"])
    assert "TF-IDF baseline" in str(err.value) and type(error).__name__ in str(err.value)


def test_a_failed_load_is_retried_not_cached():
    attempts = []

    def flaky(*a):
        attempts.append(1)
        if len(attempts) == 1:
            raise OSError("temporary")
        return FakeModel()
    matcher = SentenceEmbeddingMatcher(model_factory=flaky)
    with pytest.raises(ModelUnavailable):
        matcher.encode(["x"])
    assert matcher.encode(["x"]).shape == (1, DIM) and len(attempts) == 2


def test_wrong_output_shape_from_the_model_is_detected():
    class Bad(FakeModel):
        def encode(self, texts, **kw):
            return np.zeros((len(texts) + 1, DIM), dtype=np.float32)
    with pytest.raises(ModelUnavailable, match="unexpected shape"):
        make(Bad())[0].encode(["x"])


# ---------------------------------------------------------------- paired comparison helper
def test_paired_difference_hand_computed():
    a, b = [1.0, 0.5, 1.0, 0.0], [0.5, 0.5, 0.0, 0.0]
    out = paired_cluster_bootstrap_difference(a, b, ["x", "x", "y", "z"], n_boot=200, seed=1)
    assert out["mean_difference"] == pytest.approx((0.5 + 0 + 1.0 + 0) / 4)
    assert (out["a_better"], out["b_better"], out["tied"], out["n_queries"]) == (2, 0, 2, 4)


def test_paired_difference_flags_clear_and_unclear_results():
    clear = paired_cluster_bootstrap_difference([1.0] * 12, [0.0] * 12, list("aabbccddeeff"), n_boot=200, seed=1)
    assert clear["clear_difference"] is True and clear["interval"][0] > 0
    unclear = paired_cluster_bootstrap_difference([1, 0, 1, 0, 1, 0, 1, 0], [0, 1, 0, 1, 0, 1, 0, 1], list("aabbccdd"), n_boot=300, seed=1)
    assert unclear["clear_difference"] is False


def test_paired_difference_is_reproducible_and_validates():
    args = ([1.0, 0.2, 0.7, 0.1], [0.4, 0.2, 0.9, 0.0], ["a", "a", "b", "b"])
    assert paired_cluster_bootstrap_difference(*args, n_boot=100, seed=3) == paired_cluster_bootstrap_difference(*args, n_boot=100, seed=3)
    with pytest.raises(ValueError):
        paired_cluster_bootstrap_difference([1.0], [1.0, 2.0], ["a"])
    with pytest.raises(ValueError, match="no queries"):
        paired_cluster_bootstrap_difference([], [], [])


# ---------------------------------------------------------------- REAL MODEL smoke tests (skipped if unavailable)
CACHE = Path(__file__).resolve().parents[2] / "research" / "models_cache"


@pytest.fixture(scope="module")
def real_matcher():
    pytest.importorskip("sentence_transformers")
    matcher = SentenceEmbeddingMatcher(cache_dir=CACHE, local_files_only=True)   # never downloads inside a test
    try:
        matcher.load()
    except ModelUnavailable as exc:
        pytest.skip(f"real model not cached ({exc}). Run the Phase 9 experiment once to download it.")
    return matcher


class TestRealModel:
    """These load the ACTUAL pretrained model (CPU). They prove the real pipeline runs, not that it is accurate."""

    def test_real_embeddings_have_the_documented_shape_and_unit_length(self, real_matcher):
        v = real_matcher.encode(["Black leather purse with a metallic logo", "red umbrella"])
        assert v.shape == (2, EMBEDDING_DIM) and np.allclose(np.linalg.norm(v, axis=1), 1.0, atol=1e-4)

    def test_real_model_relates_different_words_with_similar_meaning(self, real_matcher):
        s = real_matcher.similarity(["dark wallet with a silver emblem"],
                                    ["black leather purse with a metallic logo", "red folding umbrella with a wooden handle"])
        assert s[0, 0] > s[0, 1]                              # the paraphrase scores higher than an unrelated item

    def test_real_model_is_reproducible_on_this_machine(self, real_matcher):
        texts = ["Blue Casio calculator. Sticker on the back.", "grey hoodie"]
        assert (real_matcher.encode(texts) == real_matcher.encode(texts)).all()

    def test_real_model_handles_an_empty_description_title_only(self, real_matcher):
        s = real_matcher.similarity([build_embedding_text("Black wallet", "")], [build_embedding_text("Black purse", "Found in the library.")])
        assert -1.0 < s[0, 0] <= 1.0 and s[0, 0] > 0.2

    def test_real_model_identity_and_pinned_revision_are_present_in_the_cache(self, real_matcher):
        assert (CACHE / "models--sentence-transformers--all-MiniLM-L6-v2" / "snapshots" / MODEL_REVISION).is_dir()
        assert real_matcher.load().max_seq_length == 256
