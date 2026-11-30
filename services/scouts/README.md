# M4 Scout agents

Bring in new data from at least 3 public sources (Hacker News, GitHub, Product Hunt / Reddit / YC).

## Interfaces

- Runs as a Kubernetes CronJob and on demand
- `GET /health`, `GET /ready`, `GET /metrics` (shared service kit)

## Depends on

- M5 (only route to the internet)
- M6i ingestion

## Must have (Description Section 4)

- [ ] Scheduled (CronJob) and on demand
- [ ] Per-source rate limits and failure handling
- [ ] Internet only through M5

## Status

Phase 1: skeleton only. Contracts are in `schemas/` and `docs/api-contracts.md`.
