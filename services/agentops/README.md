# M13 AgenticOps

Shows, limits and evaluates what the agents do.

## Interfaces

- `POST /trace`
- `GET /runs/{id}/trace`
- `GET /metrics`
- `GET /health`, `GET /ready`, `GET /metrics` (shared service kit)

## Depends on

- Trace volume (traces/*.jsonl)

## Must have (Description Section 4)

- [x] Tracing per run
- [x] Budgets
- [x] Prompt and rubric registry
- [x] Evaluation harness
- [x] Drift reports
- [x] Dashboard

## Status

Phase 8: implemented. See [docs/m11-m12-m13-verdict-guardrails-agenticops.md](../../docs/m11-m12-m13-verdict-guardrails-agenticops.md).
