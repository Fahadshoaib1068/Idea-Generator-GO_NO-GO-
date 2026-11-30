# Idea Generator with GO / NO-GO

This is the FAST-NUCES CS4032 Software Construction and Development semester project. It is an interactive multi-agent system that helps a student choose a project:

- **Discover:** give a profile (skills, hours, team, compute, goal) and get ranked ideas and niches that fit, including new ideas built from gaps found in public data.
- **Validate:** bring an idea and get **GO, PIVOT, NO-GO or INSUFFICIENT EVIDENCE**, with the evidence behind it, what would change it, and how stable it is.

The language model never decides the verdict. Models produce evidence-backed scores, and a deterministic, unit-tested engine (M11) turns them into the verdict.

> **Phase 1 status:** this phase sets up the foundation: architecture, shared contracts, the service kit, the gateway skeleton, tests and CI. **No infrastructure is started in this phase.** There is no Docker, Docker Compose, Kubernetes, Postgres, Redis or model server. Everything below runs with plain Python.

## Architecture

There are 14 modules. Each is an independently deployable service, with its own container on Kubernetes in the platform phase. They exchange JSON defined once in `schemas/`, and only M5 can reach the internet. For the full picture, with the module table, data flow, workflows and verdict rules, see **[docs/architecture.md](docs/architecture.md)**. The endpoints and schemas are in **[docs/api-contracts.md](docs/api-contracts.md)**.

| | Modules |
|---|---|
| Entry | M1 Web UI + API Gateway |
| Data | M2 Profile/Session/Cache, M6 Knowledge Base (RAG), M6i Ingestion |
| Agents | M3 Orchestrator, M4 Scouts, M7 Niche/Trend Analyst, M8 Idea Generators, M9 Validators |
| Models and rules | M10 Scoring Model (+ M10t fine-tuning), M11 Verdict Engine, M12 Critic/Guardrails |
| Operations | M5 Tool Layer, M13 AgenticOps, M14 Platform |

## Technology

| Concern | Choice |
|---|---|
| Language / API | Python 3.12, FastAPI, Pydantic v2, pydantic-settings, uvicorn |
| Quality | Ruff (lint + format), Mypy (strict, Pydantic plugin), Pytest |
| CI / CD | GitHub Actions on every PR (`pr-checks`). Jenkins for delivery (platform phase) |
| Runtime (later phases) | Docker (one image per module), Kubernetes, Postgres, Redis, a vector store |
| UI (later phase) | Proposed: React + Vite + TypeScript (open decision, ADR 0001) |

The decision records are in [docs/decisions/](docs/decisions/).

## Repository structure

```
README.md  pyproject.toml  requirements.txt  requirements-dev.txt  .env.example  Jenkinsfile
docs/                architecture.md, api-contracts.md, decisions/, ai-usage-log.md, contribution-table.md
schemas/             shared Pydantic contracts: profile, cards, scoring, verdict, trace, api
services/
  common/            service kit: settings, JSON logging, error format, /health /ready /metrics, app factory
  gateway/           M1 API gateway: routes → services → repositories
  ui/                M1 web UI (later phase)
  orchestrator/ scouts/ tools/ kb/ analyst/ ideation/ validators/ scorer/ verdict/ critic/ agentops/
                     M3–M13: one service each (health-only in Phase 1, README lists its must-haves)
jobs/                ingestion/ (M6i), finetune/ (M10t), evaluation/ (M13)
rubrics/             versioned rubric files, one per dimension
config/              verdict.yaml: weights, thresholds, gates (becomes a ConfigMap)
eval/                retrieval/, verdict/ (labelled set), datasets/
tests/               contracts/ (schema tests), service_tests/ (health, gateway)
k8s/                 manifests (platform phase)
.github/workflows/   pr-checks.yml
```

## Prerequisites

- Python **3.12**
- Git and, optionally, GitHub CLI (`gh`)
- Later phases also need Docker, kubectl and a local Kubernetes whose network plugin enforces NetworkPolicy (for example kind or minikube with Calico).

## Local development (lightweight)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                    # optional; defaults work for Phase 1

uvicorn services.gateway.main:app --reload --port 8001
# open http://localhost:8001/docs   (all API contracts)
# curl http://localhost:8001/health  /ready  /metrics
```

Any other module runs the same way, for example `uvicorn services.verdict.main:app --port 8011`.

## Tests and checks

These are the same commands CI runs:

```bash
ruff check .
ruff format --check .
mypy
pytest
```

## Configuration

All settings come from environment variables. Kubernetes will supply the same names through ConfigMaps and Secrets. [`.env.example`](.env.example) lists every name, without real values. **Never commit `.env` or any key or password.** `.gitignore` already excludes them.

| Variable | Meaning |
|---|---|
| `ENVIRONMENT` | development, test or production |
| `LOG_LEVEL`, `LOG_JSON` | log level, and JSON-lines output on stdout |
| `API_PREFIX` | public API version prefix (`/api/v1`) |
| `*_URL` | addresses of internal services, set at runtime and never hard-coded |
| `DATABASE_URL`, `REDIS_URL` | M2 storage (later phase) |
| `RUN_BUDGET_*` | per-run limits enforced by M3, M5 and M13 |

The verdict rules (weights, thresholds, gates) live in [`config/verdict.yaml`](config/verdict.yaml).

## Git workflow

```
feature/<task> ──PR──▶ dev ──PR (release)──▶ main
```

- Work on a `feature/*` branch with one purpose and conventional commits (`feat(verdict): add duplicate gate`).
- Open the PR into **`dev`**. The other member reviews it, and `pr-checks` must be green.
- When a complete version is ready, open a release PR from `dev` into **`main`**.
- `main` is protected: PR required, 1 approving review, the `lint-type-test` check must pass, no force pushes or deletions, and this also applies to admins.

## Deployment (later phases)

Phase 1 does not do any of this.

1. **Docker:** each module gets a multi-stage, non-root Dockerfile with pinned versions and a `.dockerignore`, tagged by commit SHA. Images are scanned with Trivy in CI.
2. **Local dev stack:** `docker-compose.yml` with Postgres, Redis, a vector store and the services. It is for development only.
3. **Kubernetes** (namespace `idea-validator`):
   - A Deployment and Service per module, and StatefulSets/PVCs for the data stores.
   - CronJobs for the scouts and ingestion, and Jobs for evaluation.
   - ConfigMaps and Secrets, probes on `/health` and `/ready`, and measured requests and limits.
   - An HPA on the gateway, and a default-deny NetworkPolicy with internet egress for M5 only.
   - Rolling updates, with `kubectl rollout undo` demonstrated.
4. **Jenkins:** build, tag and push, deploy to the test cluster, smoke test, and run the nightly evaluation against the baseline.

## Team

- Fahad ([@Fahadshoaib1068](https://github.com/Fahadshoaib1068)): repository owner and developer
- Jahanzaib ([@jahanzeb-niazi](https://github.com/jahanzeb-niazi)): developer

AI coding tools are used and logged in [docs/ai-usage-log.md](docs/ai-usage-log.md).
