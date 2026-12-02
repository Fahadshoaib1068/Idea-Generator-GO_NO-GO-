# 0001: Service architecture and technology selection

- **Status:** Proposed (needs approval from both members)
- **Date:** 2026-11-30

## Context

The system has 14 modules, and each one must be its own container on Kubernetes (at least 6 distinct images). Modules exchange JSON, every service needs `/health` and `/ready`, and the team has two people and limited time. Most of the work is agents, retrieval, a fine-tuned model and a deterministic engine. All of these have their best libraries in Python.

## Options

1. **One Python monorepo, one FastAPI service per module, with a shared schemas and service kit.**
2. A polyglot set of services (for example Node gateway, Python agents).
3. A single monolith split into containers late.

## Decision

Option 1:

- **Python 3.12 + FastAPI + Pydantic v2** for every backend module. Settings come from **pydantic-settings**, served by **uvicorn**.
- **Monorepo.** `schemas/` holds the contracts and `services/common/` holds config, JSON logging, the error format, health, metrics and the app factory. Each `services/<module>/` is its own app with its own `main.py` and, later, its own Dockerfile. The image copies only `schemas/`, `services/common/` and that module.
- **Layered backend (routes → services → repositories)**, as in Assignment 1, starting with the gateway.
- **Tooling:** Ruff (lint and format), Mypy `--strict` with the Pydantic plugin, Pytest with FastAPI `TestClient`. No infrastructure is needed for tests.
- **Storage (M2, M6):** Postgres, Redis and a vector store, introduced in later phases. A specific vector store (for example pgvector or Qdrant) is decided in a later record.
- **UI (M1):** React + Vite + TypeScript is **proposed but not decided**. This one is open for the team.

## Why

- One language means one CI job, one lint and type setup, and shared Pydantic models with no codegen.
- FastAPI generates the OpenAPI schema from the same models, so the docs cannot drift from the code.
- Making each module independently importable and testable now means containerising later is mechanical.

## Cost

- Monorepo images must avoid copying unrelated services. This needs a per-module Dockerfile and `.dockerignore` in the platform phase.
- Strict typing slows the first drafts slightly.

## AI use

Drafted by an AI coding assistant (Claude Code) from the project description and guide. The team must review and approve the options and the decision.

## Approval

Change the status to **Accepted** once both members have read this record and agree with it.

- [ ] Fahad (`Fahadshoaib1068`), date: ________
- [ ] Jahanzaib (`jahanzeb-niazi`), date: ________
