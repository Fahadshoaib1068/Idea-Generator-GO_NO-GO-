"""M6i chunking: split an idea card into citable chunks.

Every chunk keeps its card id, and its id is the evidence id the rest of the
system cites (Guide 2.2): ``<card id>#c<n>``.

- ``#c0`` is the card's headline: name and one-line summary. It is the same
  chunk M4 already cites (``card_evidence``), so scouted evidence ids stay valid.
- ``#c1`` onwards cover the cleaned text (plus problem and customer), in
  overlapping windows that end on a sentence or word boundary where possible.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from schemas.cards import IdeaCard

CHUNK_CHARS = 600
OVERLAP_CHARS = 100


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    card_id: str
    index: int
    text: str
    quote: str  # what the evidence item shows (the chunk text without the name prefix)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _windows(text: str, size: int, overlap: int) -> list[str]:
    if len(text) <= size:
        return [text] if text else []
    windows = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = max(text.rfind(". ", start, end), text.rfind("? ", start, end))
            if cut <= start + size // 2:
                cut = text.rfind(" ", start, end)
            end = cut + 1 if cut > start + size // 2 else end
        windows.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
        # Start the next window on a word boundary.
        space = text.find(" ", start, end)
        start = space + 1 if 0 <= space < end else start
    return [w for w in windows if w]


def chunk_card(card: IdeaCard) -> list[Chunk]:
    name = _clean(card.name)
    summary = _clean(card.summary)
    chunks = [Chunk(f"{card.id}#c0", card.id, 0, f"{name}. {summary}", summary)]

    body_parts = [_clean(card.text)]
    if card.problem and _clean(card.problem) not in body_parts[0]:
        body_parts.append(f"Problem: {_clean(card.problem)}")
    if card.customer:
        body_parts.append(f"Customer: {_clean(card.customer)}")
    body = " ".join(p for p in body_parts if p)
    # A body that only repeats the headline adds nothing to search.
    if body and body.lower() not in chunks[0].text.lower():
        for i, window in enumerate(_windows(body, CHUNK_CHARS, OVERLAP_CHARS), start=1):
            # The name prefix keeps every chunk findable by the product's name.
            chunks.append(Chunk(f"{card.id}#c{i}", card.id, i, f"{name}: {window}", window))
    return chunks
