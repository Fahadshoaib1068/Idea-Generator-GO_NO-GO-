# 0005: Orchestrator design (M3)

- **Status:** Proposed (needs approval from both members)
- **Date:** 2026-11-30
- **Builds on:** ADR 0003 (the verdict comes only from M11) and ADR 0004 (M2 storage). Neither is changed.

## Context

M3 must run Discover and Validate as testable state machines, with parallel agents, retries, timeouts, a budget that stops and asks the user, the ability to rerun only what changed, and a trace of every decision. Most of the modules it calls (M6–M12) don't exist yet, and the laptop can't run models or infrastructure.

## Options

- **Workflow engine:**
  1. Hand-written asyncio state machines
  2. A workflow library (LangGraph, Temporal, Celery canvas)
- **Pause and resume:**
  1. Replay from the top, skipping stored stage results
  2. Serialise continuations
- **Placement:**
  1. In the gateway process for now
  2. A separate M3 container now, with an HTTP client and SSE proxy

## Decision

- **Plain asyncio** with explicit transition tables (`RUN_TRANSITIONS`, `VALIDATE_TRANSITIONS`, `DISCOVER_TRANSITIONS`). There is no workflow framework: there's nothing extra to learn or deploy, and everything is unit-testable.
- **Agents behind Protocols**, with deterministic **mocks** until each module exists. The mocks are clearly labelled, and the M11 mock uses only the published starting rules.
- **Pause = an exception; resume = replay with memoised stages** (`ctx.completed`). On resume, no agent is called twice and no cost is charged twice.
- **Selective reruns** use a process-level `StageMemo` keyed by input fingerprints. Each scorer declares whether it reads the profile.
- **Budget checks happen before each call** (spent + estimate > limit means asking for approval). The approval is stored before the run announces the wait.
- **Failure policy:** a scorer that keeps failing abstains, and the run continues. Any other stage failure fails the run.
- **The challenge rule** (−0.5 per accepted objection, max −1.0, confidence −0.1) is applied in the orchestrator as plain arithmetic on the *inputs*. M11 is then asked again, so M11 still makes the decision.
- **SSE** for live events, with `Last-Event-ID` replay.
- **Placement:** in the gateway process for Phase 3. The separate container and HTTP client come in the platform phase.

## Consequence for Phase 2 defaults

The development default `DATABASE_URL` changes from in-memory SQLite to a local file, `./local-dev.db` (git-ignored). In-memory SQLite uses one shared connection, which breaks as soon as background runs and requests use the database at the same time. A file, like PostgreSQL, gives each session its own connection. Tests use a temporary file per app.

## Why

- Explicit tables make "valid state transitions" testable and readable.
- Replay-based resume is simple and correct for a single process. It needs no extra infrastructure.
- Fingerprint memoisation reruns only the affected stages.

## Cost and risks

- Live run context is in memory. A restart loses paused runs (their stored state remains), and runs aren't shared between gateway replicas. The separate M3 service needs a durable run store (for example, `completed` stage results in Postgres or Redis).
- Mocks hide real latency and failure modes. The retry and timeout paths are tested with fault-injecting test agents.

## AI use

Drafted by an AI coding assistant (Claude Code). The team must review the options and the decision.

## Approval

Change the status to **Accepted** once both members have read this record and agree with it.

- [ ] Fahad (`Fahadshoaib1068`), date: ________
- [ ] Jahanzaib (`jahanzeb-niazi`), date: ________
