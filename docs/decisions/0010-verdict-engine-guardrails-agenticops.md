# 0010: Verdict engine rules, critic checks and AgenticOps design

- **Status:** Proposed (needs approval from both members)
- **Date:** 2026-12-02
- **Builds on:** ADR 0003 (deterministic verdict engine), ADR 0005 (orchestrator) and ADR 0009 (scoring chain).

## Context

Description Section 5 fixes the verdict method: gates, weighted score, confidence, thresholds, sensitivity and what-if. M12 must stop unsupported claims and manipulation. M13 must trace, limit, evaluate and monitor the agents.

There is no human-labelled verdict set yet, and the laptop runs no Prometheus or Grafana.

## Decision

- **M11 is one pure Python class** with its rules in `config/verdict.yaml`.
  - Sensitivity uses exactly the 14 runs of Section 5.3, with weight shifts shared in proportion so totals stay 100. It reproduces Section 5.4.
  - What-if searches single-score raises in 0.5 steps and prefers changes that are **stable** under the same 14 runs.
  - Stability now runs for every verdict, so a GO can be BORDERLINE.
- **M12 checks claims by rules, not by a model.**
  - Ids must be real (M6 lookup), the claim's words must appear in its evidence, and instruction-like text fails a claim.
  - This is deterministic, free and testable. An LLM judge would be rate-limited on the free tier and could itself be injected.
  - The same detector backs an input rail on the gateway.
- **M13 keeps traces as JSON lines** on a volume, one file per run.
  - M11 steps are recorded in full so runs can be **replayed**. Other agent outputs stay summarised to keep traces small.
  - The registry pins rubric and prompt hashes in a reviewed lock file.
  - The dashboard is a simple page plus `/metrics`.

## Why

- Every rule is unit-tested and can be explained to a marker.
- Replaying recorded M11 inputs proves a verdict can be reproduced.
- The registry lock turns "a change means a new version" into a check.

## Cost

- The lexical claim check can reject a correct claim worded very differently from its evidence. Claims therefore carry their idea or evidence text.
- Full replay of model agents is not possible from summarised traces; only the deterministic steps are replayed.
- Without a human-labelled set, there are no confusion matrices or tuned thresholds yet.

## AI use

Drafted by AI (Claude Code), to be reviewed and changed by both members.

## Approval

Change the status to **Accepted** once both members have read this record and agree with it.

- [ ] Fahad (`Fahadshoaib1068`), date: ________
- [ ] Jahanzaib (`jahanzeb-niazi`), date: ________
