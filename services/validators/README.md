# M9 Validation agents

Four scorers in parallel: Demand and Pain, Competition and Differentiation, Feasibility for this student, Risk.

## Interfaces

- `POST /validate (internal)`
- `GET /health`, `GET /ready`, `GET /metrics` (shared service kit)

## Depends on

- M6
- M7
- M10

## Must have (Description Section 4)

- [ ] Own rubric, tools and output schema each
- [ ] Computed features plus model judgment
- [ ] Every score cites evidence ids, otherwise the scorer abstains

## Status

Phase 1: skeleton only. Contracts are in `schemas/` and `docs/api-contracts.md`.
