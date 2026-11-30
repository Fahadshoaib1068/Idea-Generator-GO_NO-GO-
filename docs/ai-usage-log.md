# AI-usage log

This log is required by the project rules (Description Section 1.3, Guide Section 11.2). It records what AI wrote, what we changed, and why. We are responsible for every line.

- **AI-generated** means an AI tool wrote it.
- **Human modification** means a change a team member made afterwards, or review findings. Leave this empty until a person has actually reviewed or changed the work. Do not fill it in on anyone's behalf.

| Date | Tool | What we asked for | What the AI generated | Human modification (what we changed) | Why |
|---|---|---|---|---|---|
| 2026-11-30 | Claude Code (Anthropic) | Task 0: connect the local folder to GitHub and invite the collaborator | `git init`, `origin` remote, collaborator invitation via `gh api`. No code | Fahad ran `gh auth login` and pushed the folder-structure commit to `main` | Repository setup |
| 2026-11-30 | Claude Code (Anthropic) | Phase 1: foundation, architecture and scaffolding | Folder structure. `schemas/` (Pydantic contracts). `services/common/` (config, logging, errors, health, metrics, app factory). Gateway with routes → services → repositories and 501 contract stubs. Health-only stubs for the other modules. Tests. Ruff, Mypy and Pytest config. CI workflow. Jenkinsfile placeholder. `config/verdict.yaml`. Docs (architecture, API contracts, ADR 0001–0003, this log, contribution table, README) | _To be filled in by the reviewers after PR review_ | Phase 1 scope |
| 2026-11-30 | Claude Code (Anthropic) | Phase 2: M2 Profile, Session and Cache | `services/storage/`: SQLAlchemy models, Alembic migration 0001, repositories, Redis/in-memory cache with version-aware keys. Gateway auth (Argon2id, JWT), profile, ideas, versions, runs and compare endpoints with per-user isolation. Database and cache readiness checks. Settings validation for production. `docker-compose.yml` (not run). Tests. Docs (`m2-storage.md`, ADR 0004, README, API contracts). Added `RunStatus.cache_hit` | _To be filled in by the reviewers after PR review_ | Phase 2 scope |
| 2026-11-30 | Claude Code (Anthropic) | Phase 3: M3 orchestrator + UI inspection | `services/orchestrator/`: agent interfaces, labelled mocks for M6–M12, run and stage state machines, budget/approval/resume, retries and timeouts, parallel scorers, selective reruns (stage memo), traces, SSE events. Gateway endpoints `/discover`, `/validate`, `/runs/{id}`, `/runs/{id}/events`, `/answer`, `/approve`. Approval and trace-index repositories. Changed the dev default DB to a SQLite file. Tests. Docs (`m3-orchestrator.md`, ADR 0005, README, API contracts) | _To be filled in by the reviewers after PR review_ | Phase 3 scope |
| | | | | | |
