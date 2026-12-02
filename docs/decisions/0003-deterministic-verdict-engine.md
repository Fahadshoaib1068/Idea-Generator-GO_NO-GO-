# 0003: Deterministic verdict engine

- **Status:** Proposed (needs approval from both members)
- **Date:** 2026-11-30

## Context

The description is explicit: "The language model never outputs the verdict." LLM judges drift unless rubrics are locked, evidence is required and scores are calibrated. Weighted scoring is standard in project selection, but close totals flip with small weight changes, so stability has to be reported.

## Options

1. **Plain-Python engine (M11) with rules from a ConfigMap.** Models only produce `DimensionScore`s with evidence.
2. Ask a model for the verdict, with the scores as context.
3. A learned classifier from scores to verdict.

## Decision

Option 1. The engine is a pure function `(scores, profile, evidence counts, config) → Verdict`, with no I/O and no randomness:

1. **Gates first, in order:**
   - Evidence: ≥3 sources and ≥2 platforms, else INSUFFICIENT_EVIDENCE.
   - Feasibility: effort ≤ `hours_per_week × weeks_available × team_size`, else NO-GO with the hours gap stated.
   - Risk: no legal or safety blocker, else NO-GO with the blocker named.
   - Duplicate: no same-user clone unless differentiation ≥ 3, else NO-GO with the product named.
2. **Weighted score** = Σ weight × score / 5, on a 0–100 scale. Weights come from the goal preset and add to 100.
3. **Confidence** = 0.7 × mean confidence + 0.3 × min(1, sources / 5). Below 0.5 the result is INSUFFICIENT_EVIDENCE: the engine abstains instead of guessing.
4. **Thresholds:** GO if score ≥ T_go and no floored dimension is below the floor. PIVOT if T_no ≤ score < T_go or the floor is breached (the weakest dimension is named). NO-GO if score < T_no. Starting values are 70, 50 and 1.5.
5. **Sensitivity:** each weight is moved ±20% (the difference shared proportionally) and the least confident score ±1. Any flip gives BORDERLINE and records what flips it.
6. **What would make it GO:** the smallest single-dimension change that changes the verdict, checked again under sensitivity.

Rules live in `config/verdict.yaml`, which is mounted as a ConfigMap and versioned (`versions.profile_weights`). Every verdict records the engine, rubric and weight versions. Cache keys include those versions.

Tests (validation phase) cover every gate, every threshold edge (69.99, 70, 49.99, 50), floor breaches, the confidence cut-off, sensitivity flips and the worked example from Description Section 5.4. That example is 70.5 → GO, about 69.9 under the feasibility-weight shift → BORDERLINE, and Competition 2 → 3 gives 73.5, a stable GO.

## Why

- The verdict is explainable (every step is visible on the card), repeatable (same input, same output) and testable with plain unit tests.
- Tuning thresholds and weights is a config change measured on the labelled set (Guide Section 10), not a prompt change.

## Cost

- The weights and thresholds are subjective. They are defended in the report, and their before and after confusion matrices come from tuning.
- Edge cases need careful float handling. Thresholds are compared as `>=`, and the score is rounded only for display.

## AI use

Drafted by an AI coding assistant (Claude Code) from Description Section 5. The team must review the formula and the starting values.

## Approval

Change the status to **Accepted** once both members have read this record and agree with it.

- [ ] Fahad (`Fahadshoaib1068`), date: ________
- [ ] Jahanzaib (`jahanzeb-niazi`), date: ________
