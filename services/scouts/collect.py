"""Bulk collection for the knowledge base: run the scouts over a list of queries.

The query list is versioned in git (``jobs/ingestion/queries.txt``), so the
dataset can be rebuilt: the same queries through the same M5 rules give the
same kind of cards (live sources change over time, so the exact cards differ).
Cards go to the de-duplicating snapshot that M6i ingestion reads::

    python -m services.scouts.collect --queries jobs/ingestion/queries.txt --limit 50
    python -m services.kb.ingest --snapshot data/snapshots/cards.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

from services.common.logging import configure_logging
from services.scouts.factory import ScoutSettings, build_runner
from services.scouts.runner import ScoutRunner, SourceStatus


def read_queries(path: str | Path) -> list[str]:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [q.strip() for q in lines if q.strip() and not q.lstrip().startswith("#")]


async def collect(
    runner: ScoutRunner, queries: list[str], limit: int, sources: list[str] | None = None
) -> dict[str, object]:
    added: Counter[str] = Counter()
    failures: Counter[str] = Counter()
    for query in queries:
        report = await runner.run(query=query, limit=limit, sources=sources)
        for result in report.sources:
            added[result.source] += result.added
            if result.status is not SourceStatus.OK:
                failures[f"{result.source}: {result.error}"] += 1
    return {
        "queries": len(queries),
        "added_by_source": dict(sorted(added.items())),
        "added": sum(added.values()),
        "failures": dict(failures.most_common()),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m services.scouts.collect")
    parser.add_argument("--queries", required=True, help="text file, one query per line")
    parser.add_argument("--limit", type=int, default=50, help="items per source per query")
    parser.add_argument("--sources", help="comma-separated subset of sources")
    args = parser.parse_args(argv)
    settings = ScoutSettings()
    configure_logging(settings.service_name, settings.log_level, settings.log_json)
    sources = [s.strip() for s in args.sources.split(",")] if args.sources else None
    result = asyncio.run(
        collect(
            build_runner(settings),
            read_queries(args.queries),
            max(1, min(args.limit, 50)),
            sources,
        )
    )
    print(json.dumps(result, indent=2))
    return 0 if result["added"] or not result["failures"] else 1


if __name__ == "__main__":
    sys.exit(main())
