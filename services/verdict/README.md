# M11 Verdict Engine

Turns the six scores into a verdict by fixed rules (Description Section 5).

## Interfaces

- `POST /verdict`
- `POST /whatif`
- `GET /health`, `GET /ready`, `GET /metrics` (shared service kit)

## Depends on

- None at runtime: rules come from a ConfigMap (config/verdict.yaml)

## Must have (Description Section 4)

- [x] Plain Python, no LLM
- [x] Same input gives same output
- [x] Rules in a ConfigMap
- [x] Unit tests for every gate, threshold edge, sensitivity check and what-if

## Status

Phase 8: implemented. See [docs/m11-m12-m13-verdict-guardrails-agenticops.md](../../docs/m11-m12-m13-verdict-guardrails-agenticops.md).
