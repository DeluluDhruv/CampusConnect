"""Unit tests for text normalisation, the keyword baseline, TF-IDF and cosine similarity (hand-computed where possible).
Skipped automatically if the optional ML packages are not installed (pip install -r requirements-ml.txt)."""
import math

import pytest

pytest.importorskip("sklearn")
np = pytest.importorskip("numpy")

from ml.matcher import KeywordOverlapMatcher, TfidfMatcher, rank_candidates  # noqa: E402
from ml.text import build_document, keyword_tokens, normalize_text  # noqa: E402

CORPUS = ["blue casio calculator with a sticker", "red umbrella with a wooden handle", "black wallet near the library",
          "blue water bottle with a dent", "grey hoodie left in the lab"]


# ---------------- normalisation ----------------
@pytest.mark.parametrize("raw,expected", [
    ("  Black CASIO fx-991 calculator!! ", "black casio fx 991 calculator"),
    ("Café   Münster", "cafe munster"),                   # accents removed
    ("it's", "it s"), ("A\tB\nC", "a b c"), ("100%", "100"), ("", ""), ("   ", ""), ("!!!", ""),
])
def test_normalize_text(raw, expected):
    assert normalize_text(raw) == expected


@pytest.mark.parametrize("missing", [None, float("nan")])
def test_missing_values_become_empty_text_not_errors(missing):
    assert normalize_text(missing) == ""


def test_numbers_are_accepted():
    assert normalize_text(991) == "991"


def test_normalisation_is_idempotent():
    once = normalize_text("Some  Messy, TEXT!")
    assert normalize_text(once) == once


def test_document_is_title_plus_description_only():
    assert build_document("Blue Calculator", "A sticker on the back.") == "blue calculator a sticker on the back"


def test_missing_or_empty_description_leaves_the_title():
    assert build_document("Black Casio", "") == build_document("Black Casio", None) == build_document("Black Casio", float("nan")) == "black casio"


def test_both_empty_gives_an_empty_document():
    assert build_document("", None) == ""


def test_keyword_tokens_drop_function_words_but_keep_directions():
    assert keyword_tokens("A sticker on the back of the calculator") == frozenset({"sticker", "back", "calculator"})


# ---------------- keyword baseline ----------------
def test_keyword_overlap_is_jaccard():
    s = KeywordOverlapMatcher().similarity(["blue calculator"], ["blue casio calculator with a sticker"])
    assert s[0, 0] == pytest.approx(2 / 4)       # shared {blue, calculator}; union {blue, calculator, casio, sticker}


def test_keyword_overlap_edge_cases():
    m = KeywordOverlapMatcher()
    assert m.similarity([""], [""])[0, 0] == 0.0                   # two empty texts: no crash, no similarity
    assert m.similarity(["red umbrella"], ["blue wallet"])[0, 0] == 0.0
    assert m.similarity(["red umbrella"], ["umbrella red"])[0, 0] == 1.0
    assert m.similarity(["a", "b"], ["c"]).shape == (2, 1)


# ---------------- TF-IDF ----------------
def test_unfitted_matcher_refuses_to_work():
    with pytest.raises(RuntimeError, match="fit"):
        TfidfMatcher().transform(["x"])
    with pytest.raises(RuntimeError):
        TfidfMatcher().similarity(["x"], ["y"])


def test_fit_validation():
    with pytest.raises(ValueError, match="empty"):
        TfidfMatcher().fit([])
    with pytest.raises(ValueError, match="no usable words"):
        TfidfMatcher().fit(["", "!!!"])
    with pytest.raises(TypeError):
        TfidfMatcher().fit("not a list")
    with pytest.raises(TypeError, match="only strings"):
        TfidfMatcher().fit(["fine", None])


def test_vectors_have_length_one_and_known_shape():
    m = TfidfMatcher().fit(CORPUS)
    x = m.transform(["blue casio calculator", "red umbrella"])
    assert x.shape == (2, len(m.vocabulary))
    for i in range(2):
        assert math.isclose(float(np.sqrt(x[i].multiply(x[i]).sum())), 1.0)


def test_identical_text_has_similarity_one_and_disjoint_text_zero():
    m = TfidfMatcher().fit(CORPUS)
    s = m.similarity(["blue casio calculator"], ["blue casio calculator", "red umbrella"])
    assert s[0, 0] == pytest.approx(1.0) and s[0, 1] == 0.0


def test_similarity_is_symmetric_and_bounded():
    m = TfidfMatcher().fit(CORPUS)
    a, b = ["blue casio calculator sticker"], ["blue calculator with a dent"]
    ab, ba = m.similarity(a, b), m.similarity(b, a)
    assert ab[0, 0] == pytest.approx(ba[0, 0]) and 0.0 <= ab[0, 0] <= 1.0


def test_matrix_shape_is_queries_by_candidates():
    m = TfidfMatcher().fit(CORPUS)
    assert m.similarity(["blue", "red", "grey"], ["wallet", "umbrella"]).shape == (3, 2)


def test_rare_words_count_more_than_common_ones():
    """The whole point of IDF. 'calculator' is in every document; 'zebra' in one."""
    docs = ["calculator zebra", "calculator", "calculator", "calculator", "calculator pen"]
    m = TfidfMatcher().fit(docs)
    shares_rare = m.similarity(["zebra"], ["calculator zebra"])[0, 0]
    shares_common = m.similarity(["calculator"], ["calculator zebra"])[0, 0]
    assert shares_rare > shares_common


def test_hand_computed_cosine_for_a_tiny_corpus():
    # Corpus: "a b" and "b c". Vocabulary a,b,c. df(a)=1, df(b)=2, df(c)=1; smooth idf = ln((1+n)/(1+df))+1.
    m = TfidfMatcher().fit(["aa bb", "bb cc"])
    idf = {"aa": math.log(3 / 2) + 1, "bb": math.log(3 / 3) + 1, "cc": math.log(3 / 2) + 1}
    va = np.array([idf["aa"], idf["bb"]]); va /= np.linalg.norm(va)          # "aa bb"
    vb = np.array([idf["bb"], idf["cc"]]); vb /= np.linalg.norm(vb)          # "bb cc"
    expected = float(va[1] * vb[0])                                          # only "bb" is shared
    assert m.similarity(["aa bb"], ["bb cc"])[0, 0] == pytest.approx(expected)


def test_words_not_seen_in_fitting_are_ignored():
    m = TfidfMatcher().fit(CORPUS)
    assert "zebra" not in m.vocabulary
    assert m.similarity(["zebra"], ["zebra"])[0, 0] == 0.0            # unknown words give an all-zero vector: score 0, no crash
    assert m.similarity(["blue zebra"], ["blue"])[0, 0] > 0.0


def test_empty_and_whitespace_texts_score_zero_without_errors():
    m = TfidfMatcher().fit(CORPUS)
    s = m.similarity(["", "   ", "!!"], ["blue casio calculator", ""])
    assert not np.isnan(s).any() and (s == 0).all()


def test_fitting_uses_only_the_texts_it_is_given():
    m = TfidfMatcher().fit(["alpha beta"])
    assert set(m.vocabulary) == {"alpha", "beta"}
    later = m.similarity(["gamma delta"], ["gamma delta"])         # transform after fit must not extend the vocabulary
    assert later[0, 0] == 0.0 and set(m.vocabulary) == {"alpha", "beta"}


def test_scoring_is_deterministic():
    a = TfidfMatcher().fit(CORPUS).similarity(["blue calculator"], CORPUS)
    b = TfidfMatcher().fit(CORPUS).similarity(["blue calculator"], CORPUS)
    assert (a == b).all()


def test_explanation_contributions_add_up_to_the_score():
    m = TfidfMatcher().fit(CORPUS)
    q, c = "blue calculator sticker", "blue casio calculator with a sticker"
    parts = m.explain(q, c, top_n=50)
    assert sum(v for _, v in parts) == pytest.approx(m.similarity([q], [c])[0, 0])
    assert [w for w, _ in parts] == [w for w, _ in sorted(parts, key=lambda t: (-t[1], t[0]))]   # biggest first
    assert {w for w, _ in parts} == {"blue", "calculator", "sticker"}


def test_explanation_of_unrelated_texts_is_empty():
    assert TfidfMatcher().fit(CORPUS).explain("red umbrella", "black wallet") == []


# ---------------- ranking ----------------
def test_rank_candidates_orders_by_score_then_id():
    ranked = rank_candidates(np.array([0.2, 0.9, 0.2, 0.5]), ["S3", "S1", "S2", "S4"])
    assert ranked == [("S1", 0.9), ("S4", 0.5), ("S2", 0.2), ("S3", 0.2)]    # tie between S2 and S3 broken by id, for stable output only


def test_rank_candidates_validation_and_empty():
    with pytest.raises(ValueError):
        rank_candidates(np.array([1.0]), ["a", "b"])
    assert rank_candidates(np.array([]), []) == []


def test_ranking_puts_the_right_candidate_first_on_a_toy_problem():
    m = TfidfMatcher().fit(CORPUS)
    candidates = ["blue casio calculator with a sticker", "red umbrella with a wooden handle", "black wallet near the library"]
    s = m.similarity(["lost my blue calculator"], candidates)[0]
    assert rank_candidates(s, ["calc", "umbrella", "wallet"])[0][0] == "calc"
