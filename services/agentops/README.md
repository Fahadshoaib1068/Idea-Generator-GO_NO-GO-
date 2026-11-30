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

- [ ] Tracing per run
- [ ] Budgets
- [ ] Prompt and rubric registry
- [ ] Evaluation harness
- [ ] Drift reports
- [ ] Dashboard

## Status

Phase 1: skeleton only. Contracts are in `schemas/` and `docs/api-contracts.md`.
