
import json
import time
from pathlib import Path

import requests

API_FANDOM = "https://marvelcinematicuniverse.fandom.com/api.php"

HEADERS = {
    "User-Agent": "Doomspedia/1.0 (https://sivaavanish.dev)"
}

CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"

REQUEST_DELAY = 0.5

# Temporary list until watch_path.yaml exists.
TITLES = ["Avengers: Endgame"]


class WikiAPIError(Exception):
    """The wiki API returned an error inside a 200 response."""
    pass


def api_call(api_url, params):
    response = requests.get(api_url, params=params, timeout=10, headers=HEADERS)
    response.raise_for_status()
    data = response.json()
    if "error" in data:
        err = data["error"]
        raise WikiAPIError(f"{err['code']}: {err['info']}")
    return data


def safe_filename(page_title):
    return page_title.replace(":", "").replace(" ", "_")


def fetch_page(api_url, page_title):
    params = {
        "action": "parse",
        "page": page_title,
        "format": "json",
        "prop": "wikitext|revid",  
        "redirects": 1,            
    }
    data = api_call(api_url, params)["parse"]
    return {
        "title": data["title"],   
        "revid": data["revid"],
        "wikitext": data["wikitext"]["*"],
    }


def get_page_cached(api_url, page_title):
    cache_file = CACHE_DIR / f"fandom__{safe_filename(page_title)}.json"

    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8")), True

    page = fetch_page(api_url, page_title)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(page, ensure_ascii=False, indent=2), encoding="utf-8")
    time.sleep(REQUEST_DELAY)
    return page, False

def get_licence_cached(api_url):
    cache_file = CACHE_DIR / "fandom__siteinfo.json"
    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    params = {"action": "query", "meta": "siteinfo", "siprop": "rightsinfo", "format": "json"}
    rights = api_call(api_url, params)["query"]["rightsinfo"]
    licence = {"name": rights["text"], "url": rights["url"]}
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(licence, ensure_ascii=False, indent=2), encoding="utf-8")
    return licence


if __name__ == "__main__":
    print("licence:", get_licence_cached(API_FANDOM)["name"])
    for title in TITLES:
        try:
            page, was_cached = get_page_cached(API_FANDOM, title)
            print(f"  {title:<35} revid={page['revid']}  {'cached' if was_cached else 'fetched'}")
        except WikiAPIError as e:
            print(f"  Skipping {title}: {e}")
