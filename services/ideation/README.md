# M8 Idea Generator agents

Ideator, Gap Analyst and Skeptic debate to propose ideas that fit the profile.

## Interfaces

- `POST /ideate (internal)`
- `GET /health`, `GET /ready`, `GET /metrics` (shared service kit)

## Depends on

- M6
- M7
- M12
- M13

## Must have (Description Section 4)

- [ ] At most 3 debate rounds
- [ ] Every idea cites its gap evidence
- [ ] Ideas defeated with evidence are dropped

## Status

Phase 1: skeleton only. Contracts are in `schemas/` and `docs/api-contracts.md`.
