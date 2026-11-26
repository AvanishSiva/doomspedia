
import json
import re
from pathlib import Path
from urllib.parse import quote

import mwparserfromhell as mw
from mwparserfromhell.nodes import Heading
from mwparserfromhell.wikicode import Wikicode

from fetch import API_FANDOM, TITLES, get_licence_cached, get_page_cached

WIKI_BASE = "https://marvelcinematicuniverse.fandom.com/wiki/"
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"


SKIP_HEADINGS = {
    "videos", "trailers", "tv spots", "clips", "special look", "featurettes",
    "music", "references", "external links", "gallery",
    "appearances", 
}

LINK_PREFIXES_TO_DROP = ("file:", "image:", "category:")


def clean_heading(title_wikicode):
    return mw.parse(str(title_wikicode)).strip_code().strip()


def clean_text(wikicode):
    body = Wikicode([n for n in wikicode.nodes if not isinstance(n, Heading)])
    text = body.strip_code()
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_entities(wikicode):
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
  
    parents = {} 
    for section in mw.parse(wikitext).get_sections(flat=True, include_lead=True):
        headings = section.filter_headings(recursive=False)
        if not headings:
            yield "(intro)", None, 1, section
            continue
        h = headings[0]
        heading = clean_heading(h.title)
        parents[h.level] = heading
        for deeper in [lvl for lvl in parents if lvl > h.level]:
            del parents[deeper]
        parent = parents.get(h.level - 1) if h.level > 2 else None
        yield heading, parent, h.level, section


def is_skipped(heading, parent):
    return heading.lower() in SKIP_HEADINGS or (parent or "").lower() in SKIP_HEADINGS


def section_url(title, heading):
    url = WIKI_BASE + quote(title.replace(" ", "_"))
    if heading != "(intro)":
        url += "#" + quote(heading.replace(" ", "_"))
    return url


def parse_infobox(lead):
    for tpl in lead.filter_templates(recursive=False):
        if len(tpl.params) < 5:        
            continue
        info = {"template": str(tpl.name).strip()}
        for p in tpl.params:
            key = str(p.name).strip().lower()
            raw = str(p.value)
            parts = [mw.parse(x).strip_code().strip() for x in re.split(r"<br\s*/?>", raw)]
            info[key] = [x for x in parts if x]
            if key in ("prev", "next"):
                links = p.value.filter_wikilinks()
                info[key] = [str(links[0].title).strip()] if links else info[key]
        return info
    return {}


def build_page(page, licence):
    title, wikitext = page["title"], page["wikitext"]
    records, appearances, infobox = [], {}, {}

    for heading, parent, level, section in iter_sections(wikitext):
        if heading == "(intro)":
            infobox = parse_infobox(section)

        if heading.lower() == "appearances" or (parent or "").lower() == "appearances":
            entities = extract_entities(section)
            if entities:
                appearances[heading.lower()] = entities
            continue

        if is_skipped(heading, parent):
            continue

        text = clean_text(section)
        if not text:                     
            continue

        records.append({
            "page_title": title,
            "section_heading": heading,
            "parent_heading": parent,
            "text": text,
            "entities": extract_entities(section),
            "source_url": section_url(title, heading),
            "licence": licence["name"],
            "licence_url": licence["url"],
            "revision_id": page["revid"],
            "release_order": None,       
        })

    page_meta = {
        "page_title": title,
        "source_url": section_url(title, "(intro)"),
        "revision_id": page["revid"],
        "infobox": infobox,
        "appearances": appearances,
        "licence": licence["name"],
    }
    return records, page_meta


def check_no_duplicates(records):
    texts = [r["text"] for r in records]
    for i, a in enumerate(texts):
        for j, b in enumerate(texts):
            if i != j and len(a) > 200 and a in b:
                raise AssertionError(
                    f"'{records[i]['section_heading']}' is duplicated inside '{records[j]['section_heading']}'"
                )


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    licence = get_licence_cached(API_FANDOM)
    all_records, all_pages = [], []

    for title in TITLES:
        page, _ = get_page_cached(API_FANDOM, title)
        records, meta = build_page(page, licence)
        check_no_duplicates(records)
        all_records += records
        all_pages.append(meta)
        print(f"{page['title']}: {len(records)} sections kept")
        for r in records:
            print(f"   {r['section_heading']:<28} {len(r['text']):>6} chars  {len(r['entities']):>3} entities")

    with open(OUT_DIR / "sections.jsonl", "w", encoding="utf-8") as f:
        for r in all_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(OUT_DIR / "pages.jsonl", "w", encoding="utf-8") as f:
        for p in all_pages:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")

    print(f"\nWrote {len(all_records)} sections and {len(all_pages)} pages to {OUT_DIR}")
