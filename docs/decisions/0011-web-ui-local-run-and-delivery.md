# 0011: Web UI stack, local run and delivery pipeline

- **Status:** Proposed (needs approval from both members)
- **Date:** 2026-12-02
- **Builds on:** ADR 0001 (service architecture and technology) and ADR 0002 (contracts).

## Context

M1 needs a browser UI for U1–U10. It must call only the gateway and must get its API address at runtime.

The laptop has little free disk on C: and does not run Docker or Kubernetes. The project still needs Docker images, scanning, CI and a Jenkins delivery pipeline. Kubernetes is a later phase.

Groq's free tier often answers 429. Agents must not block a run while they wait for it.

## Decision

- **UI: React 18 + Vite 5 + TypeScript.** It was already proposed in ADR 0001.
  - Plain CSS and React Router.
  - No state library, because the server owns the state and each page fetches what it needs.
  - Tests use Vitest and Testing Library.
- **Runtime config:** `index.html` loads `/config.js`.
  - In development it is a static file.
  - In the image, the nginx entrypoint writes it from `API_BASE`, so one image runs anywhere.
- **Live events:** SSE is read with `fetch` and a stream reader, because `EventSource` cannot send the bearer token. The page also polls `GET /runs/{id}` every 4 s, so a dropped stream never hides the result.
- **Evidence links** go through a gateway route (`GET /cards/{id}`). The browser never talks to M6.
- **Gateway protection:**
  - CORS is limited to the configured origins.
  - A per-client rate limit applies to POST, PUT and DELETE. Reads and the event stream are not limited.
  - What-if changes and challenge claims pass the M12 input rail.
- **Local run:** `scripts/dev.py` starts each module as its own uvicorn process on a fixed port (8006–8013, gateway 8001) plus the Vite dev server.
  - It uses SQLite files.
  - API keys are passed only to the processes that need them.
  - It keeps PIDs and logs under `.run/`.
  - This matches the one-container-per-module design without needing Docker on the laptop.
- **Model hosts fail fast on 429:**
  - `max_retry_after_seconds: 5` per host in `config/tool-layer.json`.
  - While a host is paused, M5 refuses new calls at once.
  - Agents then use their rule fallbacks, which are already part of every agent.
- **Images:** one multi-stage Dockerfile per module.
  - Base image `python:3.12.8-slim-bookworm`, non-root uid 10001, a `HEALTHCHECK`, uvicorn on 8000.
  - The UI is built with `node:22.12.0-alpine` and served by `nginx-unprivileged`.
- **CI (GitHub Actions)** builds all 13 images, tagged by commit SHA, and scans each with Trivy. It fails on fixable CRITICAL findings.
- **Jenkins** runs:
  1. test
  2. build
  3. push
  4. a compose smoke test (register, profile, Validate)
  5. deploy, only when `DEPLOY_TO_K8S=true` (the platform phase)
  6. a nightly evaluation

## Consequences

- One `dev.py start` brings up the whole system for testing on the laptop. Docker images are built and scanned only in CI.
- When Groq is rate-limited, runs finish with rule-based scores and the trace shows which agents fell back. This keeps runs fast, at the cost of lower-quality scores during rate limits.
- The Kubernetes manifests and the real deploy stage are still to do.

## Approval

Change the status to **Accepted** once both members have read this record and agree with it.

- [ ] Fahad (`Fahadshoaib1068`), date: ________
- [ ] Jahanzaib (`jahanzeb-niazi`), date: ________
