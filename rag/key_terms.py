import re

ORDER_AND_RELATION_WORDS = {
    "before", "after", "since", "until", "first", "last", "next", "previous", "earlier", "later",
    "father", "mother", "brother", "sister", "son", "daughter", "wife", "husband",
    "alive", "dead", "not", "never",
}
SYNONYMS = {"dad": "father", "mom": "mother", "mum": "mother", "died": "dead", "since": "after"}


def strict_words(q: str) -> set[str]:
    words = {SYNONYMS.get(w, w) for w in re.findall(r"[a-z]+", q.lower())}
    return words & ORDER_AND_RELATION_WORDS


def names(q: str) -> set[str]:
    """Capitalised words except the first word of the question: rough stand-in for names and titles."""
    tokens = re.findall(r"[A-Za-z][\w\-]*", q)
    return {t.lower().removesuffix("'s") for t in tokens[1:] if t[0].isupper()}


def same_key_terms(a: str, b: str) -> bool:
    if strict_words(a) != strict_words(b):
        return False
    na, nb = names(a), names(b)
    return na <= nb or nb <= na