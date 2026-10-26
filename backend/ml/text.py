import math
import re
import unicodedata

KEYWORD_STOPWORDS = frozenset(
    """
a an the and or but of to in on at by for with near around from into it its is are was were be been am i me my
mine we our you your this that these those there here as so if then than please
""".split()
)

_NON_WORD = re.compile(r"[^a-z0-9]+")


def normalize_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    return _NON_WORD.sub(" ", text).strip()


def build_document(title, description) -> str:
    return normalize_text(f"{normalize_text(title)} {normalize_text(description)}")


def keyword_tokens(document: str) -> frozenset[str]:
    return frozenset(t for t in normalize_text(document).split() if t not in KEYWORD_STOPWORDS)


def build_embedding_text(title, description) -> str:
    def clean(value) -> str:
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return ""
        return " ".join(unicodedata.normalize("NFKC", str(value)).split())

    t, d = clean(title), clean(description)
    if t and d:
        return f"{t.rstrip('.')}. {d}"
    return t or d
