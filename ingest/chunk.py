"""Split sections into retrieval-sized chunks: data/raw/sections.jsonl -> data/processed/chunks.jsonl

Rules:
  * A chunk never spans two sections: a chunk must have ONE release_order and ONE source_url.
  * Split on paragraph boundaries; only fall back to sentences (then words) for a paragraph
    that is too long on its own.
  * Tiny leftovers merge into the previous chunk instead of becoming a 40-char chunk.
  * chunk_id is a UUID derived from WHERE the chunk is (source, page, heading path, index),
    not from its text: a weekly refresh that edits a paragraph overwrites the same Qdrant point
    instead of leaving an orphan. (Qdrant point IDs must be UUIDs or integers.)

Size: MAX_CHARS = 1500 (about 350 tokens). nomic-embed-text can take far more, but one vector
per 350 tokens keeps each chunk about one scene, so a question about "the Battle of Titan"
matches that scene and not a 33k-char wall of Infinity War. Revisit with eval numbers (ticket #4).
"""

import json
import re
import uuid
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IN_FILE = ROOT / "data" / "raw" / "sections.jsonl"
OUT_FILE = ROOT / "data" / "processed" / "chunks.jsonl"

MAX_CHARS = 1500
MIN_CHARS = 300        # a final piece shorter than this joins the chunk before it (if it fits)
NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "doomspedia")

# Alternate-universe content (What If, "Alternate Universe Versions" sections). Kept in the
# corpus but tagged, so search can leave it out of main-timeline questions: otherwise
# "how many stones did Thanos get" retrieves the Zombie Apocalypse and Ultron universes.
# Deliberately narrow: Earth-828 (Fantastic Four) and Earth-10005 (Fox X-Men) are central
# to Doomsday, so their pages are NOT tagged.
ALT_UNIVERSE_PAGES = {"What If...?"}
ALT_UNIVERSE_HEADING = re.compile(r"^Alternate (Universe )?(Versions|Universes)$", re.I)
ALT_UNIVERSE_SECTIONS = {
    ("Incursion", "Supreme Strange's Incursion"),   # Earth-838's Thanos
    ("Incursion", "Sinister Strange's Incursion"),
}

SENTENCE_END = re.compile(r"(?<=[.!?\"”])\s+(?=[A-Z\"“'(])")


def _split_long(text, limit):
    """A paragraph longer than limit: split into sentences, then words if a sentence is huge."""
    pieces = []
    for sentence in SENTENCE_END.split(text):
        while len(sentence) > limit:
            cut = sentence.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            pieces.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if sentence:
            pieces.append(sentence)
    return pieces


def split_text(text, max_chars=MAX_CHARS, min_chars=MIN_CHARS):
    units = []
    for para in re.split(r"\n+", text):
        para = para.strip()
        if not para:
            continue
        units += [para] if len(para) <= max_chars else _split_long(para, max_chars)

    chunks, current = [], ""
    for u in units:
        sep = "\n" if current else ""
        if len(current) + len(sep) + len(u) <= max_chars:
            current += sep + u
        else:
            chunks.append(current)
            current = u
    if current:
        if chunks and len(current) < min_chars and len(chunks[-1]) + 1 + len(current) <= max_chars * 1.2:
            chunks[-1] += "\n" + current          # allow 20% over rather than a scrap chunk
        else:
            chunks.append(current)
    return chunks


def breadcrumb(section):
    path = [h for h in section["heading_path"] if h != "(intro)"]
    return " › ".join([section["page_title"], *path])


def is_alt_universe(section):
    return (section["page_title"] in ALT_UNIVERSE_PAGES
            or (section["page_title"], section["section_heading"]) in ALT_UNIVERSE_SECTIONS
            or any(ALT_UNIVERSE_HEADING.match(h) for h in section["heading_path"]))


def chunk_section(section, occurrence):
    pieces = split_text(section["text"])
    path = " > ".join(section["heading_path"])
    out = []
    for i, text in enumerate(pieces):
        key = f"{section['source']}|{section['page_title']}|{path}|{occurrence}|{i}"
        out.append({
            "chunk_id": str(uuid.uuid5(NAMESPACE, key)),
            "chunk_index": i,
            "chunk_count": len(pieces),
            # embed THIS: the breadcrumb tells the embedding whose story and which film it is
            "embed_text": f"{breadcrumb(section)}\n\n{text}",
            "text": text,                     # show/cite THIS
            **{k: v for k, v in section.items() if k != "text"},
            "alt_universe": is_alt_universe(section),
        })
    return out


def main():
    sections = [json.loads(line) for line in IN_FILE.open(encoding="utf-8")]
    seen = Counter()
    chunks = []
    for s in sections:
        key = (s["source"], s["page_title"], tuple(s["heading_path"]))
        chunks += chunk_section(s, seen[key])
        seen[key] += 1

    ids = [c["chunk_id"] for c in chunks]
    assert len(ids) == len(set(ids)), "duplicate chunk_id"
    assert all(c["text"].strip() for c in chunks), "empty chunk"
    too_big = [c for c in chunks if len(c["text"]) > MAX_CHARS * 1.2]
    assert not too_big, f"{len(too_big)} chunks over the limit"

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with OUT_FILE.open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    sizes = sorted(len(c["text"]) for c in chunks)
    print(f"{len(sections)} sections -> {len(chunks)} chunks in {OUT_FILE}")
    print(f"chars per chunk: min {sizes[0]}, median {sizes[len(sizes) // 2]}, "
          f"p95 {sizes[int(len(sizes) * .95)]}, max {sizes[-1]}")
    print("chunks by page type:", dict(Counter(c["page_type"] for c in chunks)))
    print("alt-universe chunks:", sum(c["alt_universe"] for c in chunks))


if __name__ == "__main__":
    main()
