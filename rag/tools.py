import re
from collections import Counter, defaultdict

from search import search, TOP_K
from qdrant_client.models import FieldCondition, Filter, MatchAny, MatchValue, ScoredPoint
from load import get_client
from load_v2 import COLLECTION_V2

from functools import lru_cache
from difflib import get_close_matches



#Constants

LORE_MODE = "rerank_div"
FILM_TYPES = ["film", "series"]
CHARACTER_TYPES = ["character"]

INTRO_CHUNKS = 6  # the whole intro: on big pages (Sam Wilson, Tony Stark) the later intro paragraphs say what they are now
LATEST_CHUNKS = 3 

#Helper Functions

def to_hit(record, score: float = 1.0) -> ScoredPoint:
    return ScoredPoint(id=record.id, version=0, score=score, payload=record.payload, vector=None)

def is_intro(record) -> bool:
    path = record.payload.get("heading_path") or []
    return bool(path) and path[0] == "(intro)"


def is_biography(record) -> bool:
    path = record.payload.get("heading_path") or []
    return bool(path) and path[0] == "Biography"


def intro_first(record) -> tuple:
    return (0 if is_intro(record) else 1, position(record))

def scroll_all(flt: Filter) -> list:
    client, records, offset = get_client(), [], None
    while True:
        batch, offset = client.scroll(
            COLLECTION_V2, scroll_filter=flt, limit=256, offset=offset,
            with_payload=True, with_vectors=False,
        )
        records.extend(batch)
        if offset is None:
            return records

def fuzzy_title(query: str, titles: list[str]) -> str | None:
    q = query.strip().lower()
    by_lower = {t.lower(): t for t in titles}
    if q in by_lower:
        return by_lower[q]
    contains = [t for t in titles if q in t.lower()]
    if contains:
        return min(contains, key=len)
    close = get_close_matches(q, list(by_lower), n=1, cutoff=0.6)
    return by_lower[close[0]] if close else None


def position(record) -> tuple:
    p = record.payload
    return (p.get("release_order") or 0, p.get("release_date") or "", p.get("chunk_index", 0))

def type_filter(types: list[str]) -> Filter:
    return Filter(must=[FieldCondition(key="page_type", match=MatchAny(any=types))])


#TOOL 1 -> LORE SEARCH
def lore_search(question: str, after: int | None = None, before: int | None = None, limit: int = TOP_K) -> list:
    return search(question, before=before, limit=limit, after=after, mode=LORE_MODE)


#TOOL 2 -> TIMELINE SEARCH
@lru_cache(maxsize=1)
def film_index() -> dict[str, tuple[int, object]]:
    pages = defaultdict(list)
    for r in scroll_all(type_filter(FILM_TYPES)):
        if r.payload.get("page_title"):
            pages[r.payload["page_title"]].append(r)

    index = {}
    for title, chunks in pages.items():
        orders = Counter(c.payload["release_order"] for c in chunks
                         if c.payload.get("release_order") is not None)
        if not orders:
            continue
        index[title] = (orders.most_common(1)[0][0], min(chunks, key=intro_first))
    return index

def resolve_film(title: str | None) -> tuple[str, int] | None:
    if not title:
        return None
    index = film_index()
    match = fuzzy_title(title, list(index))
    return (match, index[match][0]) if match else None
    

def timeline(from_title: str | None = None, to_title: str | None = None, question: str | None = None, limit: int = TOP_K) -> list:

    start, end = resolve_film(from_title), resolve_film(to_title)

    # A title was given but matched no film or series: don't silently return everything.
    if (from_title and not start) or (to_title and not end):
        return lore_search(question or from_title or to_title, limit=limit)

    # The router may send the two titles in either order.
    if start and end and start[1] > end[1]:
        start, end = end, start

    lo = start[1] if start else None
    hi = end[1] if end else None

    if question:
        return lore_search(question, after=lo, before=hi, limit=limit)


    # Without a topic: list titles in release order (the order comes from code, not the LLM).
    # The anchor title is included, so the model sees its release date next to the others
    # (answer.format_hits adds dates). One anchor: the anchor plus the `limit` titles nearest
    # to it on the asked side. Ties (Loki and Quantumania both at 25) are kept, since the slice
    # is by position around the anchor, not by order number.
    films = sorted(film_index().items(), key=lambda kv: (kv[1][0], kv[0]))
    in_range = [
        (title, first_chunk)
        for title, (order, first_chunk) in films
        if (lo is None or order >= lo) and (hi is None or order <= hi)
    ]
    if (start is None) != (end is None):
        anchor = (start or end)[0]
        i = next(n for n, (title, _) in enumerate(in_range) if title == anchor)
        in_range = in_range[i:i + limit + 1] if start else in_range[max(0, i - limit):i + 1]
    return [to_hit(c) for _, c in in_range]


#TOOL 3 -> CHaracter

@lru_cache(maxsize=1)
def character_intros() -> dict[str, str]:
    first = {}
    for r in scroll_all(type_filter(CHARACTER_TYPES)):
        title = r.payload.get("page_title")
        if title and (title not in first or intro_first(r) < first[title][0]):
            first[title] = (intro_first(r), r.payload.get("text", ""))
    return {title: text for title, (_, text) in first.items()}


def first_sentence(text: str) -> str:
    return re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0]


def subject_names(text: str) -> set[str]:
    """The names a page's first sentence gives its subject, lower-cased.
    'Samuel Thomas "Sam" Wilson is a ...' -> {'samuel thomas sam wilson', 'sam wilson', 'samuel wilson', 'wilson'}.
    Pages of big characters are titled by codename ("Captain America"), so this is how "Sam Wilson" finds his page."""
    m = re.match(r"^(.+?)\s+(?:is|was|are|were)\b", first_sentence(text))
    if not m:
        return set()
    full = m.group(1).strip()
    nick = re.search(r'"([^"]+)"', full)
    plain = re.sub(r"[\"']", "", full)
    words = plain.split()
    names = {plain.lower()}
    if len(words) >= 2:
        names |= {f"{words[0]} {words[-1]}".lower(), words[-1].lower()}
    if nick and words:
        names.add(f"{nick.group(1)} {words[-1]}".lower())
    return names


def find_character_page(name: str) -> str | None:
    title = fuzzy_title(name, character_titles())
    if title:
        return title
    q = re.sub(r"[\"']", "", name.strip()).lower()
    if not q:
        return None
    intros = character_intros()
    # A page *about* the person ("Sam Wilson" -> Captain America) beats one that only mentions them
    # ("... succeeded Sam Wilson as Falcon" on Joaquín Torres' page).
    subject = sorted(title for title, text in intros.items() if q in subject_names(text))
    if subject:
        return subject[0]
    alias = sorted(title for title, text in intros.items() if q in first_sentence(text).lower())
    return alias[0] if alias else None


@lru_cache(maxsize=1)
def character_titles() -> list[str]:
    return sorted({r.payload["page_title"] for r in scroll_all(type_filter(CHARACTER_TYPES))
                   if r.payload.get("page_title")})


def character_lookup(name: str, question: str | None = None) -> list:
    title = find_character_page(name)
    if title is None:
        # ROUTES.md rule 5: no character page, so fall back to lore. Use the full question when we
        # have it: "Silver Surfer" alone loses the "in First Steps" context and the answer says DK.
        return lore_search(question or name)

    page = Filter(must=[FieldCondition(key="page_title", match=MatchValue(value=title))])
    chunks = scroll_all(page)
    intro = sorted((c for c in chunks if is_intro(c)), key=position)[:INTRO_CHUNKS]
    story = sorted((c for c in chunks if is_biography(c)), key=position)
    latest = story[-LATEST_CHUNKS:]
    return [to_hit(r) for r in intro + latest]
