"""Build the committed retrieval test snapshot from a full scouted collection.

    python eval/retrieval/build_snapshot.py data/snapshots/kb-collection.jsonl

Writes ``eval/retrieval/cards.jsonl``: every card a query in ``queries.json``
marks as relevant, plus hard distractors (other cards on the same topics) and
random cards on unrelated topics (seeded, so the output is reproducible from
the same collection). CI then measures retrieval without any live API.
"""

from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = 5
HARD_PER_TOPIC = 25
RANDOM_DISTRACTORS = 150

# Topics of the hand-written queries. Cards matching a topic but not marked
# relevant are hard distractors; random distractors match none of these.
TOPICS = [
    r"invoic",
    r"\bbudget|expense|spending",
    r"\bresume|\bcv\b",
    r"language learning|learn (a )?(new )?language|vocabulary",
    r"flashcard|spaced repetition|\banki\b",
    r"kanban",
    r"time[- ]track",
    r"recipe",
    r"screenshot",
    r"markdown|note[- ]taking",
    r"\bcrm\b",
    r"booking|appointment|schedul",
    r"\btrip|itinerar|travel",
    r"accessib|screen reader|wcag",
    r"\bsql\b|database (client|gui|tool)",
    r"kubernetes|\bk8s\b",
    r"open[- ]source alternative|alternative to",
    r"analytics",
    r"email|inbox",
    r"pomodoro|focus timer",
    r"\bpdf\b",
]


def main(collection: str) -> None:
    cards = [json.loads(line) for line in Path(collection).read_text("utf-8").splitlines() if line]
    by_id = {c["id"]: c for c in cards}
    queries = json.loads((HERE / "queries.json").read_text("utf-8"))["queries"]
    relevant = {cid for q in queries for cid in q["relevant"]}
    missing = sorted(relevant - by_id.keys())
    if missing:
        raise SystemExit(f"relevant cards missing from the collection: {missing}")

    def text(card: dict[str, str]) -> str:
        return f"{card['name']} | {card['summary']}"

    chosen = set(relevant)
    for topic in TOPICS:
        rx = re.compile(topic, re.IGNORECASE)
        chosen.update([c["id"] for c in cards if rx.search(text(c))][:HARD_PER_TOPIC])
    any_topic = re.compile("|".join(f"(?:{t})" for t in TOPICS), re.IGNORECASE)
    unrelated = sorted(c["id"] for c in cards if not any_topic.search(c["text"] + text(c)))
    chosen.update(random.Random(SEED).sample(unrelated, RANDOM_DISTRACTORS))

    out = HERE / "cards.jsonl"
    with out.open("w", encoding="utf-8", newline="\n") as handle:
        for card in cards:  # collection order, so diffs stay small
            if card["id"] in chosen:
                handle.write(json.dumps(card, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"wrote {len(chosen)} cards ({len(relevant)} relevant) to {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/snapshots/kb-collection.jsonl")
