"""Turn Fandom citation codes like {{Ref|AIW}} into release dates.

Fandom cites the source of almost every paragraph with {{Ref|CODE}}. The codes are defined in
one Lua table, Module:References/data (about 1,500 of them: films, episodes, comics, novels,
deleted scenes...). Each code points at a wiki page, and each page's infobox has a date.

    {{Ref|LK206}} -> "Glorious Purpose" (Loki 2.06) -> 2023-11-09

Everything is cached in data/cache/, like the pages themselves.
"""

import json
import re
from datetime import date, datetime

import mwparserfromhell as mw

from fetch import CACHE_DIR, SOURCES, api_call, REQUEST_DELAY

import time

REFDATA_PAGE = "Module:References/data"
REFDATA_CACHE = CACHE_DIR / "fandom__Module_References_data.json"
DATES_CACHE = CACHE_DIR / "fandom__work_dates.json"

# One Lua table row:   LK206 = "''[[Glorious Purpose (episode)|Loki: 2.06: Glorious Purpose]]''",
LUA_ROW = re.compile(r'^\s*([A-Za-z0-9_]+)\s*=\s*"(.*)",?\s*$')
# Episode display text: "Loki: 2.06: Glorious Purpose"
EPISODE = re.compile(r"^(.*?): (\d+)\.(\d+):")

# Infobox fields that hold a date, best first. Films use "release", episodes "first aired",
# novels "released", comics "release1", whole series "dates".
DATE_FIELDS = ("release", "release date", "first aired", "airdate", "released",
               "release1", "published", "dates", "date")
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
DATE_PATTERNS = [
    (re.compile(rf"\b({MONTHS}) (\d{{1,2}}), (\d{{4}})"), "%B %d %Y"),     # May 2, 2008
    (re.compile(rf"\b(\d{{1,2}}) ({MONTHS}) (\d{{4}})"), "%d %B %Y"),      # 2 May 2008
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), "%Y %m %d"),              # 2008-05-02
]

SEASON_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def _api():
    return SOURCES["fandom"]["api"]


# ---------------------------------------------------------------------------
# code -> work
# ---------------------------------------------------------------------------

def load_ref_codes():
    """{code: {"work": page title, "display": text shown, "season": int|None, "series": str|None}}"""
    if REFDATA_CACHE.exists():
        lua = json.loads(REFDATA_CACHE.read_text(encoding="utf-8"))["wikitext"]
    else:
        data = api_call(_api(), {"action": "parse", "page": REFDATA_PAGE,
                                 "prop": "wikitext", "format": "json"})
        lua = data["parse"]["wikitext"]["*"]
        REFDATA_CACHE.write_text(json.dumps({"wikitext": lua}, ensure_ascii=False), encoding="utf-8")

    codes = {}
    for line in lua.splitlines():
        m = LUA_ROW.match(line)
        if not m:
            continue
        code, value = m.group(1), m.group(2).replace('\\"', '"')
        links = mw.parse(value).filter_wikilinks()
        if not links:
            continue
        target = str(links[0].title).split("#")[0].strip()
        # "Iron Man (film)/Credits", ".../Home Video": the date lives on the main page
        work = target.split("/")[0].strip() or target
        display = re.sub(r"'{2,}", "", mw.parse(value).strip_code()).strip()
        ep = EPISODE.match(str(links[0].text or ""))
        codes[code] = {
            "work": work,
            "display": display,
            "series": ep.group(1) if ep else None,
            "season": int(ep.group(2)) if ep else None,
            "episode": int(ep.group(3)) if ep else None,
        }
    return codes


def codes_in(wikicode, known_codes):
    """Citation codes in a piece of wikitext, in order, deduplicated.

    Two forms: {{Ref|AIW}}, and a re-used named ref <ref name="AIW"/> (the Ref template names
    its <ref> after the code, so editors sometimes reuse it by name).
    """
    found = []
    for tpl in wikicode.filter_templates():
        if str(tpl.name).strip().lower() == "ref" and tpl.has(1):
            found.append(str(tpl.get(1).value).strip())
    for m in re.finditer(r'<ref\s+name\s*=\s*"?([A-Za-z0-9_]+)"?\s*/>', str(wikicode)):
        if m.group(1) in known_codes:
            found.append(m.group(1))
    return list(dict.fromkeys(found))


# ---------------------------------------------------------------------------
# work -> date
# ---------------------------------------------------------------------------

def parse_date(text):
    """LATEST date in a string, or None. 'April 30, 2008 (intl)<br>May 2, 2008 (U.S.)' -> 2008-05-02

    Latest, not earliest: rounding later is the safe direction (see assign_timeline in build.py),
    and it matches watch_path.yaml, which uses US release dates.
    """
    found = []
    for rx, fmt in DATE_PATTERNS:
        for m in rx.finditer(text):
            try:
                found.append(datetime.strptime(" ".join(m.groups()), fmt).date())
            except ValueError:
                pass
    return max(found) if found else None


def date_from_wikitext(wikitext):
    """The release date from a page's infobox."""
    for tpl in mw.parse(wikitext, skip_style_tags=True).filter_templates(recursive=False):
        params = {str(p.name).strip().lower(): str(p.value) for p in tpl.params}
        for field in DATE_FIELDS:
            if field in params:
                d = parse_date(params[field])
                if d:
                    return d
    return None


def get_work_dates(titles):
    """{title: "YYYY-MM-DD" or None}. Fetches only titles not cached yet, 50 per request."""
    cache = json.loads(DATES_CACHE.read_text(encoding="utf-8")) if DATES_CACHE.exists() else {}
    missing = sorted(t for t in set(titles) if t not in cache)

    for i in range(0, len(missing), 50):
        batch = missing[i:i + 50]
        data = api_call(_api(), {
            "action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main",
            "titles": "|".join(batch), "redirects": 1, "format": "json", "formatversion": 2,
        })["query"]
        # asked-for title -> final title, through normalisation and redirects
        final = {t: t for t in batch}
        for hop in data.get("normalized", []) + data.get("redirects", []):
            for t, cur in final.items():
                if cur == hop["from"]:
                    final[t] = hop["to"]
        by_title = {}
        for p in data["pages"]:
            if "revisions" in p:
                d = date_from_wikitext(p["revisions"][0]["slots"]["main"]["content"])
                by_title[p["title"]] = d.isoformat() if d else None
        for t in batch:
            cache[t] = by_title.get(final[t])
        time.sleep(REQUEST_DELAY)

    if missing:
        DATES_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True),
                               encoding="utf-8")
    return {t: cache.get(t) for t in titles}


# ---------------------------------------------------------------------------
# helpers for series pages
# ---------------------------------------------------------------------------

def season_from_heading(heading):
    """'Season Two' -> 2, 'Season 3' -> 3, anything else -> None."""
    m = re.match(r"season (\w+)$", heading.strip().lower())
    if not m:
        return None
    word = m.group(1)
    return int(word) if word.isdigit() else SEASON_WORDS.get(word)


def series_name(page_title):
    """'Loki (TV series)' -> 'Loki' (the name episode codes use)."""
    return re.sub(r"\s*\((TV series|series)\)$", "", page_title)


def season_premieres(codes):
    """{(series, season): work title of episode 1}, from the episode codes."""
    out = {}
    for c in codes.values():
        if c["series"] and c["episode"] == 1:
            out.setdefault((c["series"], c["season"]), c["work"])
    return out


def order_for_date(iso, watch_dates):
    """Position on the watch path: how many watch-path titles were out by this date.

    A section dated the day Endgame came out gets Endgame's release_order, so
    'catch me up from Endgame' (release_order > Endgame's) correctly leaves it out.
    """
    if iso is None:
        return None
    return sum(1 for d in watch_dates if d <= iso)


def today():
    return date.today().isoformat()
