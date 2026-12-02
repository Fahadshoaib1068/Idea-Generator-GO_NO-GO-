"""M13 trace store: one JSON-lines file per run on the trace volume
(``traces/<run_id>.jsonl``, Guide Figure 1 "Files on volumes"), plus the
summaries the dashboard shows."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from schemas.trace import TraceKind, TraceRecord


@dataclass
class RunSummary:
    run_id: str
    steps: int = 0
    cost_usd: float = 0.0
    tokens: int = 0
    latency_ms_by_agent: dict[str, float] = field(default_factory=dict)
    calls_by_agent: dict[str, int] = field(default_factory=dict)
    errors: int = 0
    retries: int = 0
    cache_hits: int = 0
    fallbacks: int = 0
    approvals: int = 0
    dropped_ideas: int = 0
    verdict: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def summarise(run_id: str, records: list[TraceRecord]) -> RunSummary:
    summary = RunSummary(run_id=run_id, steps=len(records))
    latency: defaultdict[str, float] = defaultdict(float)
    calls: Counter[str] = Counter()
    for r in records:
        summary.cost_usd += r.cost_usd
        summary.tokens += r.tokens_in + r.tokens_out
        summary.retries += r.retries
        summary.errors += int(r.error is not None)
        summary.cache_hits += int(r.cache_hit)
        if r.kind is not TraceKind.DECISION:
            latency[r.agent] += r.latency_ms
            calls[r.agent] += 1
        model = r.model or ""
        summary.fallbacks += int(model.startswith(("hosted", "rules@")) or "fallback" in model)
        if r.kind is TraceKind.DECISION:
            summary.approvals += int(r.input == "approval_requested")
            summary.dropped_ideas += int(r.input == "idea_dropped")
        if r.tool in ("m11_verdict", "m11_whatif") and isinstance(r.output, dict):
            summary.verdict = r.output.get("verdict")
    summary.cost_usd = round(summary.cost_usd, 6)
    summary.latency_ms_by_agent = {a: round(v, 1) for a, v in sorted(latency.items())}
    summary.calls_by_agent = dict(sorted(calls.items()))
    return summary


class TraceStore:
    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)

    def _path(self, run_id: str) -> Path:
        if not run_id.startswith("run_") or "/" in run_id or "\\" in run_id or ".." in run_id:
            raise ValueError("invalid run id")
        return self.directory / f"{run_id}.jsonl"

    def append(self, records: list[TraceRecord]) -> int:
        self.directory.mkdir(parents=True, exist_ok=True)
        by_run: defaultdict[str, list[TraceRecord]] = defaultdict(list)
        for record in records:
            by_run[record.run_id].append(record)
        for run_id, items in by_run.items():
            known = {r.step_id for r in self.read(run_id)}
            with self._path(run_id).open("a", encoding="utf-8") as handle:
                for record in items:
                    if record.step_id not in known:  # resending a run is harmless
                        handle.write(record.model_dump_json(by_alias=True) + "\n")
        return len(records)

    def read(self, run_id: str) -> list[TraceRecord]:
        path = self._path(run_id)
        if not path.exists():
            return []
        return [
            TraceRecord.model_validate_json(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def runs(self) -> list[str]:
        if not self.directory.exists():
            return []
        files = sorted(self.directory.glob("run_*.jsonl"), key=lambda p: p.stat().st_mtime)
        return [p.stem for p in reversed(files)]

    def summaries(self, limit: int = 50) -> list[RunSummary]:
        return [summarise(run_id, self.read(run_id)) for run_id in self.runs()[:limit]]

    def totals(self, limit: int = 200) -> dict[str, Any]:
        summaries = self.summaries(limit)
        verdicts = [s for s in summaries if s.verdict]
        latency: defaultdict[str, list[float]] = defaultdict(list)
        for s in summaries:
            for agent, ms in s.latency_ms_by_agent.items():
                latency[agent].append(ms / max(1, s.calls_by_agent.get(agent, 1)))
        calls = sum(sum(s.calls_by_agent.values()) for s in summaries)
        return {
            "runs": len(summaries),
            "cost_per_verdict_usd": round(sum(s.cost_usd for s in verdicts) / len(verdicts), 6)
            if verdicts
            else None,
            "mean_latency_ms_by_agent": {
                a: round(sum(v) / len(v), 1) for a, v in sorted(latency.items())
            },
            "cache_hit_rate": round(sum(s.cache_hits for s in summaries) / calls, 3)
            if calls
            else None,
            "fallbacks": sum(s.fallbacks for s in summaries),
            "approvals": sum(s.approvals for s in summaries),
            "errors": sum(s.errors for s in summaries),
            "verdicts": dict(Counter(s.verdict for s in verdicts)),
        }


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str) + "\n", encoding="utf-8")
