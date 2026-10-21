"""Turning a report into clean text that a similarity method can compare.

Why we normalise: "Black CASIO calculator!!" and "black casio calculator" mean the same thing, but a computer
compares characters. Normalising removes differences that carry no meaning (capital letters, punctuation, extra spaces).

Which fields are used: ONLY the title and the description. Category, location, date, colour, brand and marks are
deliberately NOT mixed into the text, so their contribution can be measured separately (see signals.py).
"""
import math
import re
import unicodedata

# A tiny list of everyday function words, used ONLY by the simple keyword baseline (a keyword search ignores them).
# We deliberately do not use scikit-learn's built-in English list: it also contains words like "back", "front",
# "bottom" and "side", which matter a lot when describing lost items ("sticker on the back").
KEYWORD_STOPWORDS = frozenset("""
a an the and or but of to in on at by for with near around from into it its is are was were be been am i me my
mine we our you your this that these those there here as so if then than please
""".split())

_NON_WORD = re.compile(r"[^a-z0-9]+")


def normalize_text(value) -> str:
    """Lower-case, strip accents/odd characters, turn punctuation into spaces, collapse spaces.

    Accepts anything: None, NaN (what a spreadsheet library gives for an empty cell), numbers or text.
    Missing values become the empty string, so an empty description never causes a crash.

    >>> normalize_text("  Black CASIO fx-991 calculator!! ")
    'black casio fx 991 calculator'
    """
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    return _NON_WORD.sub(" ", text).strip()


def build_document(title, description) -> str:
    """The text we compare: title + description, normalised. A missing description simply leaves the title.

    The title is included once. (We could repeat it to give it more weight, but that would be an arbitrary
    tuning choice, and this phase avoids those.)
    """
    return normalize_text(f"{normalize_text(title)} {normalize_text(description)}")


def keyword_tokens(document: str) -> frozenset[str]:
    """The set of meaningful words in a document (for the keyword-overlap baseline)."""
    return frozenset(t for t in normalize_text(document).split() if t not in KEYWORD_STOPWORDS)


def build_embedding_text(title, description) -> str:
    """The text given to a sentence-embedding model: the same two fields as build_document (title + description).

    Unlike TF-IDF, an embedding model reads word ORDER and punctuation and was trained on natural sentences, so we do
    NOT lower-case or strip punctuation here. We only trim stray spaces/control characters and join the title and the
    description with a full stop. A missing description leaves just the title; two missing fields give "".

    >>> build_embedding_text("Black wallet", "Has a silver logo.")
    'Black wallet. Has a silver logo.'
    """
    def clean(value) -> str:
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return ""
        return " ".join(unicodedata.normalize("NFKC", str(value)).split())

    t, d = clean(title), clean(description)
    if t and d:
        return f"{t.rstrip('.')}. {d}"
    return t or d
