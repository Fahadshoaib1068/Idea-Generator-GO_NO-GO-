# 0002: Shared schemas and API contracts

- **Status:** Proposed (needs approval from both members)
- **Date:** 2026-11-30

## Context

The guide says: "Define each schema once, validate every input and output against it, and keep the schema files in the repository." Many modules produce and consume the same records (scores, evidence, verdicts, traces). If those definitions drift, integration bugs appear late and are hard to find.

## Options

1. **Pydantic models in one shared `schemas/` package**, with OpenAPI and JSON Schema generated from them.
2. Hand-written JSON Schema files, with models generated per service.
3. Each service defines its own models.

## Decision

Option 1.

- Field names follow the guide exactly. Additions are allowed (`DimensionScore.abstained`, `Verdict.reasons`), but no guide field is renamed or removed.
- The trace time field is `timestamp` in Python, as the Phase 1 task listed, and is serialised as `ts`, as the guide examples show. Both names are accepted on input.
- **Strict models:** `extra="forbid"`, strings stripped, enums for every closed set, and id patterns (`card_…`, `card_…#cN`, `idea_…`, `run_…`, `u_…`).
- **Invariants live in the schema**, so no service can emit an invalid record:
  - A score cites evidence ids or abstains with confidence 0, and its rubric must match its dimension.
  - Weights add to 100, and `T_no ≤ T_go`.
  - A verdict that flips under sensitivity is BORDERLINE, GO is impossible with a failed gate, and PIVOT names its weakest dimension.
- **Public API** under `/api/v1`. Health, ready and metrics endpoints are unversioned. There is one error envelope `{"error": {code, message, details, request_id}}` for all services.
- Contract endpoints exist in the gateway now and return `501 not_implemented`, so the OpenAPI document is complete from Phase 1.

## Why

- Each record has one definition, and each module gets type checking (Mypy) and runtime validation for free.
- Putting invariants in the schema turns rule violations into test failures, not silent bad data.

## Cost

- Every image depends on `schemas/`, so a schema change can affect several services. Breaking changes need a version bump and coordinated PRs.
- Strict `extra="forbid"` means producers must update the schema before adding a field.

## AI use

Drafted by an AI coding assistant (Claude Code). The field lists were checked against Guide Section 2, and the team must review them.

## Approval

Change the status to **Accepted** once both members have read this record and agree with it.

- [ ] Fahad (`Fahadshoaib1068`), date: ________
- [ ] Jahanzaib (`jahanzeb-niazi`), date: ________
