
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import quote

import mwparserfromhell as mw
from mwparserfromhell.nodes import Heading
from mwparserfromhell.wikicode import Wikicode

from fetch import SOURCES, get_licence_cached, get_page_cached, load_watch_path
from timeline import (codes_in, get_work_dates, load_ref_codes, order_for_date,
                      season_from_heading, season_premieres, series_name)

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
    # Footnotes: strip_code keeps their text, so "[https://... Article Title]" got glued into
    # the sentence ("Strange went.Article Title Next."). Citations were already read from the
    # raw wikitext (timeline.codes_in), so nothing is lost.
    for tag in body.filter_tags():
        if str(tag.tag).strip().lower() == "ref":
            try:
                body.remove(tag)
            except ValueError:
                pass
    text = body.strip_code()
    text = re.sub(r"'{2,}", "", text)          # the '' / ''' markers we told the parser to ignore
    text = re.sub(r"(?m)^\s*(\([^)]*\)\s*)+$", "", text)   # "(depiction)": a template ate the name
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


def build_page(entry, page, licence, ref_codes):
    source, title, wikitext = entry["source"], page["title"], page["wikitext"]
    records, appearances, infobox = [], {}, {}
    shared = {
        "page_title": title,
        "source": source,
        "page_type": entry["type"],
        "release_date": entry["release_date"],     # per section: set by assign_timeline()
        "release_order": entry["release_order"],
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
        # "To be added": stub sections on pages for characters only announced for Doomsday
        text = re.sub(r"(?i):?\s*\bto be added\b\.?", "", text).strip()
        if not text:                     # headings that only hold subsections, or placeholders
            continue

        records.append({
            **shared,
            "section_heading": heading,
            "parent_heading": ancestors[-1] if ancestors else None,
            "heading_path": [*ancestors, heading],
            "text": text,
            "entities": extract_entities(section),
            "source_url": section_url(source, title, heading),
            # read from the RAW wikitext: clean_text() has already thrown the templates away
            "_codes": codes_in(section, ref_codes),
        })

    page_meta = {
        **shared,
        "source_url": section_url(source, title, "(intro)"),
        "infobox": infobox,
        "appearances": appearances,
        "sections_kept": len(records),
    }
    return records, page_meta


def assign_timeline(records, entry, ref_codes, work_dates, premieres, watch_dates):
    """Give every section its own release_date / release_order, and say how we got it.

    release_order_source:
      page       film/series page: the page's own release (or its season's premiere)
      citation   the latest work the section cites with {{Ref|CODE}}
      inherited  no citations; biography sections run in story order, so take the section before
      page_max   no citations, not biography (intro, Personality, Abilities...): these sum up
                 the whole page, so take the latest date cited anywhere on it
      unknown    nothing to go on: latest watch-path date, to be safe

    Every fallback rounds LATER, never earlier. For "catch me up from X", tagging a fact too
    late only repeats something the user saw; tagging it too early drops it from their recap.
    """
    is_series = entry["type"] == "series"
    if is_series:
        name = series_name(entry["title"])
        seasons = {s: work_dates.get(w) for (n, s), w in premieres.items() if n == name}
        seasons = {s: d for s, d in seasons.items() if d}
    latest_watch = max(watch_dates)

    for r in records:
        cited = {}
        for code in r.pop("_codes"):
            info = ref_codes.get(code)
            if info is None:
                r.setdefault("_unknown_codes", []).append(code)
                continue
            cited.setdefault(info["work"], (info["display"], work_dates.get(info["work"])))
        r["cites"] = [display for display, _ in cited.values()]
        dates = [d for _, d in cited.values() if d]
        r["_cite_date"] = max(dates) if dates else None

    page_max = max((r["_cite_date"] for r in records if r["_cite_date"]), default=None)
    prev_bio_date = None

    for r in records:
        cite_date = r.pop("_cite_date")
        if entry["type"] in ("film", "series"):
            base, how = entry["release_date"], "page"
            if is_series and seasons:
                season = next((season_from_heading(h) for h in reversed(r["heading_path"])
                               if season_from_heading(h)), None)
                # a season's synopsis -> that season; intro/cast/production -> latest season
                base = seasons.get(season) or max(seasons.values())
                base = max(base, entry["release_date"])
            if cite_date and cite_date > base:
                base, how = cite_date, "citation"
            r["release_date"], r["release_order_source"] = base, how
        else:
            in_bio = r["heading_path"][0].lower() == "biography"
            if cite_date:
                r["release_date"], r["release_order_source"] = cite_date, "citation"
            elif in_bio and prev_bio_date:
                r["release_date"], r["release_order_source"] = prev_bio_date, "inherited"
            elif page_max:
                r["release_date"], r["release_order_source"] = page_max, "page_max"
            else:
                r["release_date"], r["release_order_source"] = latest_watch, "unknown"
            if in_bio:
                prev_bio_date = r["release_date"]
        r["release_order"] = order_for_date(r["release_date"], watch_dates)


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
    ref_codes = load_ref_codes()
    premieres = season_premieres(ref_codes)
    watch_dates = sorted(e["release_date"] for e in entries if e["release_date"])

    # Pass 1: split every page into sections and collect the citation codes.
    built, all_pages = [], []
    for entry in entries:
        page, _ = get_page_cached(entry["source"], entry["title"])
        records, meta = build_page(entry, page, licences[entry["source"]], ref_codes)
        check_no_duplicates(records)
        built.append((entry, records))
        all_pages.append(meta)
        chars = sum(len(r["text"]) for r in records)
        flag = "  <-- nothing kept" if not records else ""
        print(f"  {entry['source']:<9} {page['title']:<45} {len(records):>4} sections {chars/1000:>7.1f}k chars{flag}")

    # Pass 2: one batch of date lookups for every cited work (and each season's first episode).
    works = {ref_codes[c]["work"] for _, recs in built for r in recs for c in r["_codes"] if c in ref_codes}
    works |= {w for (name, _), w in premieres.items()
              if any(series_name(e["title"]) == name for e in entries if e["type"] == "series")}
    work_dates = get_work_dates(sorted(works))
    # A cited work that is ON the watch path must use the watch-path date, or a section citing
    # Doctor Strange (Oct 25 intl premiere) would sort before the film itself (Nov 4 US).
    for e in entries:
        if e["source"] == "fandom" and e["release_date"] and e["title"] in work_dates:
            work_dates[e["title"]] = e["release_date"]

    all_records, unknown_codes, undated = [], Counter(), sorted(w for w, d in work_dates.items() if not d)
    for entry, records in built:
        assign_timeline(records, entry, ref_codes, work_dates, premieres, watch_dates)
        for r in records:
            unknown_codes.update(r.pop("_unknown_codes", []))
        all_records += records

    with open(OUT_DIR / "sections.jsonl", "w", encoding="utf-8") as f:
        for r in all_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(OUT_DIR / "pages.jsonl", "w", encoding="utf-8") as f:
        for p in all_pages:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")

    total_chars = sum(len(r["text"]) for r in all_records)
    print(f"\nWrote {len(all_records)} sections ({total_chars/1e6:.1f}M chars) from {len(all_pages)} pages to {OUT_DIR}")

    # Coverage table: page_type x release_order_source
    how = ["page", "citation", "inherited", "page_max", "unknown"]
    table = Counter((r["page_type"], r["release_order_source"]) for r in all_records)
    print(f"\n  {'':<10}" + "".join(f"{h:>10}" for h in how) + f"{'total':>8}")
    for t in ["film", "series", "character", "concept"]:
        row = [table[(t, h)] for h in how]
        print(f"  {t:<10}" + "".join(f"{n:>10}" for n in row) + f"{sum(row):>8}")
    unk = [r for r in all_records if r["release_order_source"] == "unknown"]
    print(f"  unknown: {len(unk)} ({len(unk) / len(all_records):.1%})")
    for r in unk:
        print(f"     {r['page_title']} > {' > '.join(r['heading_path'])}")
    if unknown_codes:
        print(f"  citation codes not in Module:References/data: {dict(unknown_codes.most_common())}")
    if undated:
        print(f"  cited works with no date in their infobox ({len(undated)}): {undated}")
