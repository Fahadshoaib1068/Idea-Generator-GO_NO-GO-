# M12 Critic and Guardrails

Stops unsupported claims and manipulation.

## Interfaces

- `POST /check`
- `GET /health`, `GET /ready`, `GET /metrics` (shared service kit)

## Depends on

- M6

## Must have (Description Section 4)

- [x] Claim check against evidence
- [x] Injection defence (fetched text is data)
- [x] Input rail
- [x] Approval above budget

## Status

Phase 8: implemented. See [docs/m11-m12-m13-verdict-guardrails-agenticops.md](../../docs/m11-m12-m13-verdict-guardrails-agenticops.md).
