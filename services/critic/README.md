# M12 Critic and Guardrails

Stops unsupported claims and manipulation.

## Interfaces

- `POST /check`
- `GET /health`, `GET /ready`, `GET /metrics` (shared service kit)

## Depends on

- M6

## Must have (Description Section 4)

- [ ] Claim check against evidence
- [ ] Injection defence (fetched text is data)
- [ ] Input rail
- [ ] Approval above budget

## Status

Phase 1: skeleton only. Contracts are in `schemas/` and `docs/api-contracts.md`.
