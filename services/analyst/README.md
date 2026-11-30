# M7 Niche and Trend Analyst

Clusters cards into niches and finds rising, flat and saturated niches and gaps.

## Interfaces

- `POST /niches (internal)`
- `GET /gaps (internal)`
- `GET /health`, `GET /ready`, `GET /metrics` (shared service kit)

## Depends on

- M6

## Must have (Description Section 4)

- [ ] Named niches
- [ ] Monthly time series
- [ ] A list of gaps that feeds M8 and M9

## Status

Phase 1: skeleton only. Contracts are in `schemas/` and `docs/api-contracts.md`.
