"""Scheduled scouting job (a Kubernetes CronJob later), also usable by hand.

    python -m services.scouts.job                       # scheduled mode: newest items
    python -m services.scouts.job --query "lab reports" --limit 5 --sources hackernews,github

Safe to run repeatedly: cards are de-duplicated by (source, item id) in the
snapshot store. Exit code 0 if at least one source succeeded, 1 if none did.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from services.common.logging import configure_logging
from services.scouts.factory import ScoutSettings, build_runner
from services.scouts.runner import ScoutReport, ScoutRunner, SourceStatus


async def run_job(
    argv: list[str] | None = None,
    settings: ScoutSettings | None = None,
    runner: ScoutRunner | None = None,
) -> ScoutReport:
    parser = argparse.ArgumentParser(prog="python -m services.scouts.job")
    parser.add_argument("--query", help="search all sources for this (on-demand style)")
    parser.add_argument("--limit", type=int, default=10, help="items per source (max 50)")
    parser.add_argument("--sources", help="comma-separated: hackernews,github,reddit,producthunt")
    args = parser.parse_args(argv)
    settings = settings or ScoutSettings()
    configure_logging(settings.service_name, settings.log_level, settings.log_json)
    runner = runner or build_runner(settings)
    sources = [s.strip() for s in args.sources.split(",")] if args.sources else None
    return await runner.run(query=args.query, limit=max(1, min(args.limit, 50)), sources=sources)


def main() -> int:
    report = asyncio.run(run_job())
    summary = report.model_dump(mode="json", exclude={"cards"})
    summary["added"] = report.added
    print(json.dumps(summary, indent=2))
    return 0 if any(s.status is SourceStatus.OK for s in report.sources) else 1


if __name__ == "__main__":
    sys.exit(main())
