# M5 Tool Layer

The single controlled exit to the internet.

## Interfaces

- `POST /fetch`
- `GET /health`, `GET /ready`, `GET /metrics` (shared service kit)

## Depends on

- Internet (allow-listed domains only)

## Must have (Description Section 4)

- [ ] Connectors and domain allow-list
- [ ] Rate limits and robots.txt
- [ ] Response cache
- [ ] Sanitiser that strips instructions aimed at models
- [ ] NetworkPolicy: the only pods with internet egress

## Status

Phase 1: skeleton only. Contracts are in `schemas/` and `docs/api-contracts.md`.
