# M1 API Gateway

This is the only entrance to the system. It handles login, rate limits and input validation, and routes requests to the orchestrator. The browser never talks to any other service directly.

## Layout (routes → services → repositories)

| Layer | Path | Rule |
|---|---|---|
| Routes | `routes/` | HTTP only: parse, validate (Pydantic), call a service, return a model |
| Services | `services/` | Business rules. No HTTP or SQL |
| Repositories | `repositories/` | Storage only. In-memory now, Postgres with M2 |
| Wiring | `dependencies.py` | FastAPI dependencies that hand services to routes |

## Endpoints

These are served under `/api/v1`. `/health`, `/ready` and `/metrics` are unversioned. The full table is in [`docs/api-contracts.md`](../../docs/api-contracts.md).

In Phase 1, every public endpoint already exists with its request and response schema. Each one returns `501 not_implemented`, using the shared error format, until its phase lands. The profile service and repository are implemented and unit-tested. They wait only on authentication.

## Run locally

```bash
uvicorn services.gateway.main:app --reload --port 8001
# http://localhost:8001/docs  (OpenAPI, all contracts)
```
