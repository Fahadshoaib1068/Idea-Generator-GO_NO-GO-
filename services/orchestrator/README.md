# M3 Orchestrator

Supervisor that runs the Discover and Validate workflows as testable state machines.

## Interfaces

- `POST /runs (internal, from gateway)`
- `GET /runs/{id}`
- `GET /health`, `GET /ready`, `GET /metrics` (shared service kit)

## Depends on

- M6
- M7
- M8
- M9
- M11
- M12
- M13
- M2

## Must have (Description Section 4)

- [ ] Parallel agents (four scorers at once)
- [ ] Retries and timeouts per step
- [ ] Stop at budget and ask the user (approval)
- [ ] Re-run only what changed
- [ ] Every decision traced to M13

## Status

Phase 3: implemented as a library (`agents.py`, `mocks.py`, `runtime.py`, `workflows.py`, `service.py`) that runs inside the gateway process. Other modules are mocks behind interfaces. `main.py` is still the health-only service app; the separate container comes in the platform phase. Full description: [docs/m3-orchestrator.md](../../docs/m3-orchestrator.md).
