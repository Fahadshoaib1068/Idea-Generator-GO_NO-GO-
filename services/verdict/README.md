# M11 Verdict Engine

Turns the six scores into a verdict by fixed rules (Description Section 5).

## Interfaces

- `POST /verdict`
- `POST /whatif`
- `GET /health`, `GET /ready`, `GET /metrics` (shared service kit)

## Depends on

- None at runtime: rules come from a ConfigMap (config/verdict.yaml)

## Must have (Description Section 4)

- [ ] Plain Python, no LLM
- [ ] Same input gives same output
- [ ] Rules in a ConfigMap
- [ ] Unit tests for every gate, threshold edge, sensitivity check and what-if

## Status

Phase 1: skeleton only. Contracts are in `schemas/` and `docs/api-contracts.md`.
