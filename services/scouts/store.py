"""Where scouted cards go until M6 ingestion exists: a de-duplicating store.

Card ids are derived from (source, native id), so fetching the same item again
never creates a second card. ``JsonlCardStore`` is the snapshot the guide asks
for ("keep a snapshot of your card data"); M6i ingestion will read it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from schemas.cards import IdeaCard


@dataclass(frozen=True)
class UpsertResult:
    added: int
    duplicates: int


class CardStore(Protocol):
    async def upsert(self, cards: list[IdeaCard]) -> UpsertResult: ...

    async def all(self) -> list[IdeaCard]: ...


class InMemoryCardStore:
    def __init__(self) -> None:
        self._cards: dict[str, IdeaCard] = {}

    async def upsert(self, cards: list[IdeaCard]) -> UpsertResult:
        added = duplicates = 0
        for card in cards:
            if card.id in self._cards:
                duplicates += 1
            else:
                self._cards[card.id] = card
                added += 1
        return UpsertResult(added, duplicates)

    async def all(self) -> list[IdeaCard]:
        return list(self._cards.values())


class JsonlCardStore:
    """Append-only JSON-lines snapshot; ids already in the file are skipped."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def _ids(self) -> set[str]:
        if not self.path.exists():
            return set()
        ids = set()
        with self.path.open(encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    ids.add(json.loads(line)["id"])
        return ids

    async def upsert(self, cards: list[IdeaCard]) -> UpsertResult:
        known = self._ids()
        fresh = []
        for card in cards:
            if card.id not in known:
                known.add(card.id)
                fresh.append(card)
        if fresh:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                for card in fresh:
                    handle.write(card.model_dump_json() + "\n")
        return UpsertResult(len(fresh), len(cards) - len(fresh))

    async def all(self) -> list[IdeaCard]:
        if not self.path.exists():
            return []
        with self.path.open(encoding="utf-8") as handle:
            return [IdeaCard.model_validate_json(line) for line in handle if line.strip()]
