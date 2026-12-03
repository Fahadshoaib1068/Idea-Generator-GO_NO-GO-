"""M13 AgenticOps: shows, limits and evaluates what the agents do.

- ``POST /trace``: store trace records (one or many) on the trace volume.
- ``GET /runs/{run_id}/trace``: a run's records; ``GET /runs``: run summaries.
- ``GET /runs/{run_id}/replay``: re-run the run's M11 steps from recorded inputs.
- ``GET /registry``: prompt and rubric versions, and drift against the lock.
- ``GET /dashboard``: cost per verdict, latency per agent, cache hit rate,
  fallbacks, approvals and errors (HTML), from the stored traces.
- ``GET /metrics``: the same totals in Prometheus text.

Budgets are enforced by M3 (``RUN_BUDGET_USD``, ``RUN_BUDGET_TOKENS``) with the
M12 approval policy. Evaluation and drift reports are jobs
(``services.agentops.evaluate``, ``services.agentops.drift``).

Run locally: ``uvicorn services.agentops.main:app --port 8013``
"""

from __future__ import annotations

import html
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from schemas.api import ErrorResponse, TraceAccepted
from schemas.trace import TraceRecord
from services.agentops.registry import compare_to_lock, snapshot
from services.agentops.replay import replay
from services.agentops.store import TraceStore
from services.common.app import create_app
from services.common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "agentops"
    traces_dir: str = "traces"


def _metrics(store: TraceStore, service: str) -> str:
    totals = store.totals()
    lines = [
        "# HELP agentops_runs_total Runs with stored traces.",
        "# TYPE agentops_runs_total gauge",
        f'agentops_runs_total{{service="{service}"}} {totals["runs"]}',
    ]
    for key in ("fallbacks", "approvals", "errors"):
        lines.append(f'agentops_{key}_total{{service="{service}"}} {totals[key]}')
    if totals["cost_per_verdict_usd"] is not None:
        lines.append(
            f'agentops_cost_per_verdict_usd{{service="{service}"}} {totals["cost_per_verdict_usd"]}'
        )
    for agent, ms in totals["mean_latency_ms_by_agent"].items():
        lines.append(f'agentops_agent_latency_ms{{service="{service}",agent="{agent}"}} {ms}')
    return "\n".join(lines) + "\n"


def create_agentops_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    store = TraceStore(settings.traces_dir)
    app = create_app(settings, title="AgenticOps (M13)")
    app.state.metrics_extensions.append(lambda: _metrics(store, settings.service_name))
    router = APIRouter(tags=["internal"])
    errors: dict[int | str, dict[str, Any]] = {
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    }

    @router.post("/trace", response_model=list[TraceAccepted], responses=errors)
    async def trace(body: list[TraceRecord]) -> list[TraceAccepted]:
        store.append(body)
        return [TraceAccepted(run_id=r.run_id, step_id=r.step_id) for r in body]

    @router.get("/runs/{run_id}/trace", response_model=list[TraceRecord], responses=errors)
    async def run_trace(run_id: str) -> list[TraceRecord]:
        try:
            records = store.read(run_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if not records:
            raise HTTPException(status_code=404, detail="no trace for this run")
        return records

    @router.get("/runs")
    async def runs(limit: int = 50) -> dict[str, Any]:
        return {"totals": store.totals(), "runs": [s.as_dict() for s in store.summaries(limit)]}

    @router.get("/runs/{run_id}/replay")
    async def run_replay(run_id: str) -> dict[str, Any]:
        steps = replay(store, run_id)
        return {
            "run_id": run_id,
            "all_match": all(s.matches for s in steps) if steps else None,
            "steps": [{**s.__dict__, "matches": s.matches} for s in steps],
        }

    @router.get("/registry")
    async def registry() -> dict[str, Any]:
        current = snapshot()
        return {**current, "drift": compare_to_lock(current)}

    @router.get("/dashboard", response_class=HTMLResponse)
    async def dashboard() -> str:
        totals = store.totals()

        def row(cells: list[Any]) -> str:
            return "<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in cells) + "</tr>"

        latency = "".join(row([a, ms]) for a, ms in totals["mean_latency_ms_by_agent"].items())
        recent = "".join(
            row(
                [
                    s.run_id,
                    s.verdict or "-",
                    f"{s.cost_usd:.4f}",
                    s.tokens,
                    s.fallbacks,
                    s.approvals,
                    s.errors,
                ]
            )
            for s in store.summaries(20)
        )
        return f"""<!doctype html><html><head><meta charset="utf-8"><title>AgenticOps</title>
<style>body{{font-family:system-ui,sans-serif;margin:2rem}}
table{{border-collapse:collapse;margin:1rem 0}}
td,th{{border:1px solid #ccc;padding:4px 8px;text-align:left}}</style></head><body>
<h1>AgenticOps dashboard (M13)</h1>
<table><tr><th>Runs</th><th>Cost per verdict (USD)</th><th>Cache hit rate</th><th>Fallbacks</th>
<th>Approvals</th><th>Errors</th><th>Verdicts</th></tr>
{
            row(
                [
                    totals["runs"],
                    totals["cost_per_verdict_usd"],
                    totals["cache_hit_rate"],
                    totals["fallbacks"],
                    totals["approvals"],
                    totals["errors"],
                    totals["verdicts"],
                ]
            )
        }</table>
<h2>Mean latency per call by agent (ms)</h2><table><tr><th>Agent</th><th>ms</th></tr>{
            latency
        }</table>
<h2>Recent runs</h2><table><tr><th>Run</th><th>Verdict</th><th>Cost</th><th>Tokens</th>
<th>Fallbacks</th><th>Approvals</th><th>Errors</th></tr>{recent}</table></body></html>"""

    app.include_router(router)
    return app


app = create_agentops_app()
