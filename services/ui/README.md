# M1 Web UI

This is the browser interface: chat, live agent progress, the verdict card, the approval prompt, history and comparison. It calls only the gateway (M1). The API address is set at runtime, never baked into the build.

## Must have (Description Section 4)

- [ ] API address set at runtime (served config, not a build-time constant)
- [ ] Login and profile screens (U1)
- [ ] Discover results with verdicts (U2)
- [ ] Live view of running agent, tool calls and spend (U3, SSE from `GET /runs/{id}/events`)
- [ ] Approval prompt for expensive steps (U4)
- [ ] Clarifying questions and verdict card: gates, six scores with evidence links, weights, confidence, stability (U5, U6)
- [ ] "What would make this GO?" and version 2 (U7), "Challenge" a claim (U8)
- [ ] History and side-by-side comparison (U9), INSUFFICIENT EVIDENCE explanation (U10)
- [ ] Component tests

## Status

Phase 1: not started. The frontend stack is still an open team decision: React + Vite + TypeScript is proposed (see `docs/decisions/0001-service-architecture-and-technology.md`).
