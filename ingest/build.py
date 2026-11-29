
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import quote

import mwparserfromhell as mw
from mwparserfromhell.nodes import Heading
from mwparserfromhell.wikicode import Wikicode

from fetch import SOURCES, get_licence_cached, get_page_cached, load_watch_path

OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"

# Skipped in BOTH sources. A section is skipped if its heading OR any heading above it is here,
# so "Other" under "Videos" goes, and "Box office" under "Release" goes.
SKIP_ALWAYS = {
    "videos", "trailers", "tv spots", "clips", "special look", "featurettes",
    "music", "references", "external links", "external links", "gallery", "notes",
    "posters", "logos", "behind the scenes", "trivia", "see also", "further reading",
    "appearances",   # lists, not prose -> kept as metadata in pages.jsonl instead
}

# Wikipedia film pages are mostly real-world production and box-office detail. Fan questions
# are about the story, so keep Plot, Cast, Premise, Episodes, Franchise and Sequel sections only.
# (Fandom "Production" stays: for Avengers: Doomsday it's most of what exists before release.)
SKIP_BY_SOURCE = {
    "wikipedia": {
        "production", "release", "reception", "marketing", "video games",
        "documentary special", "viewership",
    },
    "fandom": set(),
}

LINK_PREFIXES_TO_DROP = ("file:", "image:", "category:")


def clean_heading(title_wikicode):
    return re.sub(r"'{2,}", "", parse(str(title_wikicode)).strip_code()).strip()


def parse(text):
    # skip_style_tags: treat '' and ''' as plain text. Otherwise ONE unclosed '' (the Thunderbolts*
    # infobox has one) swallows the rest of the page and every heading after it disappears.
    return mw.parse(text, skip_style_tags=True)


def clean_text(wikicode):
    """Plain text without the heading line, with runs of blank lines collapsed."""
    body = parse(str(Wikicode([n for n in wikicode.nodes if not isinstance(n, Heading)])))
    # Image links: strip_code would keep "thumb|upright|caption" as if it were text.
    for link in body.filter_wikilinks():
        if str(link.title).strip().lower().startswith(LINK_PREFIXES_TO_DROP):
            try:
                body.remove(link)
            except ValueError:
                pass  # already gone with an outer image link
    text = body.strip_code()
    text = re.sub(r"'{2,}", "", text)          # the '' / ''' markers we told the parser to ignore
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_entities(wikicode):
    """Link targets, in order, deduplicated. Drops files, categories and bare years."""
    seen, out = set(), []
    for link in wikicode.filter_wikilinks():
        target = str(link.title).split("#")[0].strip()
        if not target or target.lower().startswith(LINK_PREFIXES_TO_DROP) or target.isdigit():
            continue
        if target not in seen:
            seen.add(target)
            out.append(target)
    return out


def iter_sections(wikitext):
    """Yield (heading, ancestors, wikicode) with NO subsection text inside.

    flat=True stops "Plot" from also containing "Encore".
    ancestors = headings above this one, nearest last, e.g. ["Release", "Box office"].
    """
    open_headings = {}  # level -> heading
    for section in parse(wikitext).get_sections(flat=True, include_lead=True):
        headings = section.filter_headings(recursive=False)
        if not headings:
            yield "(intro)", [], section
            continue
        h = headings[0]
        heading = clean_heading(h.title)
        for lvl in [lvl for lvl in open_headings if lvl >= h.level]:
            del open_headings[lvl]
        ancestors = [open_headings[lvl] for lvl in sorted(open_headings)]
        open_headings[h.level] = heading
        yield heading, ancestors, section


def is_skipped(source, heading, ancestors):
    skip = SKIP_ALWAYS | SKIP_BY_SOURCE[source]
    return any(h.lower() in skip for h in [heading, *ancestors])


def section_url(source, title, heading):
    url = SOURCES[source]["wiki_base"] + quote(title.replace(" ", "_"))
    if heading != "(intro)":
        url += "#" + quote(heading.replace(" ", "_"))
    return url


def parse_infobox(lead):
    """The first big template in the lead (Movie, Character, Infobox film...) as a dict."""
    for tpl in lead.filter_templates(recursive=False):
        if len(tpl.params) < 5:          # skips DISPLAYTITLE, Short description, Quote...
            continue
        info = {"template": str(tpl.name).strip()}
        for p in tpl.params:
            key = str(p.name).strip().lower()
            raw = str(p.value)
            parts = [re.sub(r"'{2,}", "", parse(x).strip_code()).strip() for x in re.split(r"<br\s*/?>|\n\*", raw)]
            parts = [x for x in parts if x]
            if parts:
                info[key] = parts
            # prev/next: keep the real page title, not the display text
            if key in ("prev", "next"):
                links = p.value.filter_wikilinks()
                if links:
                    info[key] = [str(links[0].title).strip()]
        return info
    return {}


def build_page(entry, page, licence):
    source, title, wikitext = entry["source"], page["title"], page["wikitext"]
    records, appearances, infobox = [], {}, {}
    shared = {
        "page_title": title,
        "source": source,
        "page_type": entry["type"],
        "release_date": entry["release_date"],
        "release_order": entry["release_order"],   # None for characters/concepts until ticket #2
        "licence": licence["name"],
        "licence_url": licence["url"],
        "revision_id": page["revid"],
    }

    for heading, ancestors, section in iter_sections(wikitext):
        if heading == "(intro)":
            infobox = parse_infobox(section)

        # Appearances lists -> metadata (e.g. {"locations": [...], "events": [...]})
        if heading.lower() == "appearances" or "Appearances" in ancestors:
            entities = extract_entities(section)
            if entities:
                appearances[heading.lower()] = entities
            continue

        if is_skipped(source, heading, ancestors):
            continue

        text = clean_text(section)
        if not text:                     # headings that only hold subsections
            continue

        records.append({
            **shared,
            "section_heading": heading,
            "parent_heading": ancestors[-1] if ancestors else None,
            "text": text,
            "entities": extract_entities(section),
            "source_url": section_url(source, title, heading),
        })

    page_meta = {
        **shared,
        "source_url": section_url(source, title, "(intro)"),
        "infobox": infobox,
        "appearances": appearances,
        "sections_kept": len(records),
    }
    return records, page_meta


def check_no_duplicates(records):
    """Acceptance criterion: no section's text appears inside another's."""
    texts = [r["text"] for r in records]
    for i, a in enumerate(texts):
        if len(a) <= 200:
            continue
        for j, b in enumerate(texts):
            if i != j and a in b:
                raise AssertionError(
                    f"{records[i]['page_title']}: '{records[i]['section_heading']}' "
                    f"is duplicated inside '{records[j]['section_heading']}'"
                )


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    entries = load_watch_path()
    licences = {s: get_licence_cached(s) for s in SOURCES}
    all_records, all_pages = [], []

    for entry in entries:
        page, _ = get_page_cached(entry["source"], entry["title"])
        records, meta = build_page(entry, page, licences[entry["source"]])
        check_no_duplicates(records)
        all_records += records
        all_pages.append(meta)
        chars = sum(len(r["text"]) for r in records)
        flag = "  <-- nothing kept" if not records else ""
        print(f"  {entry['source']:<9} {page['title']:<45} {len(records):>4} sections {chars/1000:>7.1f}k chars{flag}")

    with open(OUT_DIR / "sections.jsonl", "w", encoding="utf-8") as f:
        for r in all_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(OUT_DIR / "pages.jsonl", "w", encoding="utf-8") as f:
        for p in all_pages:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")

    total_chars = sum(len(r["text"]) for r in all_records)
    by_type = Counter(r["page_type"] for r in all_records)
    print(f"\nWrote {len(all_records)} sections ({total_chars/1e6:.1f}M chars) from {len(all_pages)} pages to {OUT_DIR}")
    print("sections by page type:", dict(by_type))
