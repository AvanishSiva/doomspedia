
import json
import re
import time
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "data" / "cache"
WATCH_PATH = ROOT / "data" / "watch_path.yaml"

# One entry per wiki. Both run MediaWiki, so the same calls work on each.
SOURCES = {
    "fandom": {
        "api": "https://marvelcinematicuniverse.fandom.com/api.php",
        "wiki_base": "https://marvelcinematicuniverse.fandom.com/wiki/",
    },
    "wikipedia": {
        "api": "https://en.wikipedia.org/w/api.php",
        "wiki_base": "https://en.wikipedia.org/wiki/",
    },
}

HEADERS = {
    "User-Agent": "Doomspedia/1.0 (https://sivaavanish.dev)"
}

REQUEST_DELAY = 0.5

VALID_TYPES = {"film", "series", "character", "concept"}


class WikiAPIError(Exception):
    """The wiki API returned an error inside a 200 response."""
    pass


class WatchPathError(Exception):
    """watch_path.yaml has a mistake in it."""
    pass


def api_call(api_url, params):
    response = requests.get(api_url, params=params, timeout=20, headers=HEADERS)
    response.raise_for_status()
    data = response.json()
    if "error" in data:
        err = data["error"]
        raise WikiAPIError(f"{err['code']}: {err['info']}")
    return data


def safe_filename(page_title):
    # Keep letters, digits, - and _ only. "Thunderbolts*" -> "Thunderbolts", "X-Men '97" -> "X-Men_97"
    return re.sub(r"[^A-Za-z0-9_-]+", "_", page_title).strip("_")


def load_watch_path():
    """Read watch_path.yaml, check it, and work out release_order from release_date."""
    entries = yaml.safe_load(WATCH_PATH.read_text(encoding="utf-8"))

    seen = set()
    for e in entries:
        where = e.get("title", "<no title>")
        if not e.get("title"):
            raise WatchPathError(f"entry without a title: {e}")
        if e.get("source") not in SOURCES:
            raise WatchPathError(f"{where}: source must be one of {list(SOURCES)}")
        if e.get("type") not in VALID_TYPES:
            raise WatchPathError(f"{where}: type must be one of {sorted(VALID_TYPES)}")
        if e["type"] in ("film", "series") and not e.get("release_date"):
            raise WatchPathError(f"{where}: films and series need a release_date")
        key = (e["source"], e["title"])
        if key in seen:
            raise WatchPathError(f"{where}: listed twice")
        seen.add(key)

    # release_order is derived, never typed by hand: 1 = earliest release.
    dated = sorted((e for e in entries if e.get("release_date")), key=lambda e: e["release_date"])
    for order, e in enumerate(dated, start=1):
        e["release_order"] = order
    for e in entries:
        e.setdefault("release_order", None)
        if e.get("release_date"):
            e["release_date"] = str(e["release_date"])   # YAML gives a date object; JSON needs a string
        else:
            e["release_date"] = None
    return entries


def fetch_page(source, page_title):
    params = {
        "action": "parse",
        "page": page_title,
        "format": "json",
        "prop": "wikitext|revid",
        "redirects": 1,
    }
    data = api_call(SOURCES[source]["api"], params)["parse"]
    return {
        "title": data["title"],
        "source": source,
        "revid": data["revid"],
        "wikitext": data["wikitext"]["*"],
    }


def get_page_cached(source, page_title):
    cache_file = CACHE_DIR / f"{source}__{safe_filename(page_title)}.json"

    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8")), True

    page = fetch_page(source, page_title)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(page, ensure_ascii=False, indent=2), encoding="utf-8")
    time.sleep(REQUEST_DELAY)
    return page, False


def get_licence_cached(source):
    cache_file = CACHE_DIR / f"{source}__siteinfo.json"
    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    params = {"action": "query", "meta": "siteinfo", "siprop": "rightsinfo", "format": "json"}
    rights = api_call(SOURCES[source]["api"], params)["query"]["rightsinfo"]
    licence = {"name": rights["text"], "url": rights["url"]}
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(licence, ensure_ascii=False, indent=2), encoding="utf-8")
    return licence


if __name__ == "__main__":
    entries = load_watch_path()
    for source in SOURCES:
        print(f"licence ({source}): {get_licence_cached(source)['name']}")

    counts = {"fetched": 0, "cached": 0, "skipped": 0}
    started = time.time()
    for e in entries:
        try:
            page, was_cached = get_page_cached(e["source"], e["title"])
        except (WikiAPIError, requests.RequestException) as err:
            counts["skipped"] += 1
            print(f"  SKIP  {e['source']:<9} {e['title']}: {err}")
            continue
        status = "cached" if was_cached else "fetched"
        counts[status] += 1
        size_kb = len(page["wikitext"]) / 1024
        print(f"  {status:<7} {e['source']:<9} {e['title']:<45} {size_kb:>6.0f} KB")

    print(f"\n{len(entries)} pages: {counts['fetched']} fetched, {counts['cached']} cached, "
          f"{counts['skipped']} skipped in {time.time() - started:.0f}s")
