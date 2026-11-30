# M10 Scoring Model

Fine-tuned 1B to 3B model (LoRA / QLoRA) in its own container that applies the rubrics.

## Interfaces

- `POST /score`
- `GET /health`, `GET /ready`, `GET /metrics` (shared service kit)

## Depends on

- Model weights (release asset or registry, never Git)
- Hosted model fallback

## Must have (Description Section 4)

- [ ] At least 300 training examples, at least 60 checked by hand
- [ ] Validate output against the schema; retry once, then fall back to the hosted model
- [ ] Comparison of base, fine-tuned and hosted models

## Status

Phase 1: skeleton only. Contracts are in `schemas/` and `docs/api-contracts.md`.
