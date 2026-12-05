# Idea Generator with GO / NO-GO

This is the FAST-NUCES CS4032 Software Construction and Development semester project. It is an interactive multi-agent system that helps a student choose a project:

- **Discover:** give a profile (skills, hours, team, compute, goal) and get ranked ideas and niches that fit, including new ideas built from gaps found in public data.
- **Validate:** bring an idea and get **GO, PIVOT, NO-GO or INSUFFICIENT EVIDENCE**, with the evidence behind it, what would change it, and how stable it is.

The language model never decides the verdict. Models produce evidence-backed scores, and a deterministic, unit-tested engine (M11) turns them into the verdict.

> **Status (Phase 11, complete):**
>
> - **Phase 1** set up the foundation: shared contracts, the service kit, the gateway skeleton and CI.
> - **Phase 2** adds **M2**: PostgreSQL models and Alembic migrations, repositories, registration and login (Argon2id + JWT), the profile, history, run and compare endpoints with per-user isolation, and the Redis verdict and retrieval cache. See **[docs/m2-storage.md](docs/m2-storage.md)**.
>
> - **Phase 3** adds **M3, the orchestrator**: Discover and Validate as state machines, with parallel scorers, retries and timeouts, a budget with approval and resume, selective reruns, traces, and SSE live events. The other agents (M6–M12) are **mocks** for now. See **[docs/m3-orchestrator.md](docs/m3-orchestrator.md)**.
> - **Phase 4** adds **M5, the tool layer** (the only exit to the internet: allow-list, URL and redirect safety, robots.txt, per-domain rate limits, 429 handling, cache, prompt-injection sanitiser) and **M4, the scouts** (Hacker News, GitHub and Reddit official APIs, de-duplicated cards, on-demand and scheduled). See **[docs/m4-m5-scouts-tools.md](docs/m4-m5-scouts-tools.md)**.
> - **Phase 5** adds **M6, the knowledge base**, and **M6i, ingestion**. Cards go to PostgreSQL and chunk embeddings to ChromaDB under shared card ids. Search is hybrid: vector + BM25, rank fusion, then cross-encoder reranking, with source, date and niche filters. A Redis retrieval cache, freshness and coverage stats, and a CI retrieval quality gate on 26 hand-written queries complete it. **Product Hunt** (official API) joins Hacker News and GitHub as the third live source. See **[docs/m6-knowledge-base.md](docs/m6-knowledge-base.md)**.
> - **Phase 6** adds **M7, the niche and trend analyst**: 51 named niches, monthly series, rising/flat/saturated labels and evidence-backed gaps. It also adds **M8, the debate agents** (Ideator, Gap Analyst, Skeptic), which may cite only evidence they were given. Hosted-model calls (Groq by default, or Gemini) go through M5, with a rule-based fallback. See **[docs/m7-m8-analyst-ideation.md](docs/m7-m8-analyst-ideation.md)**.
> - **Phase 7** adds **versioned rubrics** (`rubrics/`) and **M9, the four scorers**. They compute features in code, ask M10 for a judgment, use rules as a fallback, and cite evidence or abstain. It also adds **M10, the scoring model** (a fine-tuned model via llama.cpp, schema and citation checks, retry, then a hosted fallback) and **M10t**: dataset builder, hand-check sheet, Colab QLoRA notebook and model comparison. See **[docs/m9-m10-validation-finetuning.md](docs/m9-m10-validation-finetuning.md)**.
> - **Phase 8** adds the following. See **[docs/m11-m12-m13-verdict-guardrails-agenticops.md](docs/m11-m12-m13-verdict-guardrails-agenticops.md)**.
>   - **M11, the deterministic verdict engine**: gates, score, confidence, thresholds, 14-run sensitivity (BORDERLINE) and what-if. It reproduces the description's worked example.
>   - **M12, the critic and guardrails**: claim check against evidence, injection defence, the input rail on the gateway, and the approval policy.
>   - **M13, AgenticOps**: per-run traces with replay, a prompt and rubric registry, an evaluation harness, a drift report and a dashboard.
> - **Phase 9** adds the following. See **[docs/m1-ui-integration-delivery.md](docs/m1-ui-integration-delivery.md)**.
>   - **The web UI** (React + Vite + TypeScript), with every screen U1–U10, wired to the real modules.
>   - The last two gateway endpoints, **what-if** and **challenge**, plus evidence links, CORS and rate limits.
>   - A one-command local run (`scripts/dev.py`).
>   - The delivery pipeline without Kubernetes: a Dockerfile per module, GitHub Actions UI checks, image builds with a Trivy scan, a Jenkinsfile and a compose smoke test.
> - **Phase 10** completes the remaining non-Kubernetes work:
>   - page and step caps on every run, and Kubernetes manifest validation in CI
>   - a 40-idea labelled set with an evaluation and threshold-tuning tool, and rule fixes found with it (see **[docs/verdict-tuning.md](docs/verdict-tuning.md)**)
>   - the model comparison
>   - review sheets for the hand checks and retrieval queries
>
>   The labels, hand checks and query review started as AI drafts and were recorded by both members on 2026-12-02.
> - **Phase 11** completes the platform (M14). See **[k8s/README.md](k8s/README.md)** and **[jenkins/README.md](jenkins/README.md)**:
>   - **Kubernetes** on a local k3d cluster, namespace `idea-validator`: a Deployment per module, StatefulSets for PostgreSQL and Chroma, CronJobs for the scouts and ingestion, Jobs for migrations and evaluation, ConfigMaps and a Secret, probes, requests and limits measured with `kubectl top`, an HPA on the gateway, a default-deny NetworkPolicy (only M5 reaches the internet), and rolling updates with `kubectl rollout undo`.
>   - **Jenkins**, running in a container: test, build, push, deploy, smoke test (a failure rolls back), and a nightly evaluation.
>   - **The fine-tuned model** `scorer-lora@v1` is served by llama.cpp in the cluster. The GGUF file is a **release asset**, not in git (see [Releases](#releases)).
>   - The project report is in `docs/report/`.
>
> **On the development laptop** everything runs as plain Python processes on SQLite with an in-memory cache (`scripts/dev.py`). PostgreSQL and Redis are used by the container stack (`docker-compose.app.yml`) and in CI, not on the laptop.

## Architecture

There are 14 modules. Each is an independently deployable service, with its own container on Kubernetes. They exchange JSON defined once in `schemas/`, and only M5 can reach the internet. For the full picture, with the module table, data flow, workflows and verdict rules, see **[docs/architecture.md](docs/architecture.md)**. The endpoints and schemas are in **[docs/api-contracts.md](docs/api-contracts.md)**.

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
| CI / CD | GitHub Actions `CI` workflow on every PR (lint, types, tests, retrieval gate, UI checks, image build + Trivy scan, manifest validation). Jenkins delivers merged code to Kubernetes (build, push, deploy, smoke test, nightly evaluation) |
| Storage (M2) | PostgreSQL (SQLAlchemy 2 async + asyncpg, Alembic migrations), Redis (redis-py asyncio). SQLite and an in-memory cache for lightweight runs |
| Auth | Argon2id password hashing (argon2-cffi), HS256 JWT access tokens (PyJWT) |
| Runtime | Docker (one image per module), Kubernetes (k3d), ChromaDB vector store, llama.cpp for the fine-tuned model |
| UI | React + Vite + TypeScript (see [ADR 0011](docs/decisions/0011-web-ui-local-run-and-delivery.md)) |

The decision records are in [docs/decisions/](docs/decisions/).

## Repository structure

```
README.md  pyproject.toml  requirements.txt  requirements-dev.txt  requirements-kb.txt  .env.example  Jenkinsfile  .dockerignore
docker-compose.app.yml  the whole system from the module images (Jenkins smoke test)
alembic.ini          migrations config (URL comes from DATABASE_URL)
docker-compose.yml   PostgreSQL + Redis for integration tests (not run on the dev laptop)
docs/                architecture.md, api-contracts.md, m1-ui-integration-delivery.md, m2-storage.md, m3-orchestrator.md, m4-m5-scouts-tools.md, m6-knowledge-base.md, m7-m8-analyst-ideation.md, m9-m10-validation-finetuning.md, m11-m12-m13-verdict-guardrails-agenticops.md, verdict-tuning.md, decisions/, report/ (final report and screenshots), ai-usage-log.md, contribution-table.md
schemas/             shared Pydantic contracts: profile, cards, scoring, verdict, trace, api
services/
  common/            service kit: settings, JSON logging, error format, /health /ready /metrics, app factory
  gateway/           M1 API gateway: routes → services (auth, profile, ideas) → M2 repositories
  storage/           M2: SQLAlchemy models, Alembic migrations, repositories, Redis cache
  orchestrator/      M3: agent interfaces, mocks, state machines, runtime, Discover/Validate workflows
  tools/             M5: allow-list policy, fetcher, robots, rate limits, sanitiser, POST /fetch
  scouts/            M4: source connectors, runner, de-duplicating store, job (CronJob), collect, POST /scout
  analyst/           M7: clustering, trends, gaps (job), POST /niches/select, GET /niches /gaps
  ideation/          M8: Ideator, Gap Analyst, Skeptic (model via M5 or rules), POST /ideate /enrich /object
  validators/        M9: features, rubric rules, four scorers, POST /scorers/{name}
  scorer/            M10: POST /score (fine-tuned model, hosted fallback); M10t dataset and comparison
  llm/               shared model client: schema-checked JSON through M5, replay for tests
  kb/                M6/M6i: chunking, embeddings, Chroma store, BM25, rerank, hybrid retriever, ingestion, POST /search
  ui/                M1 web UI: React + Vite + TypeScript, Dockerfile (nginx, runtime /config.js)
  verdict/ critic/ agentops/   M11, M12, M13: one service each
jobs/                ingestion/ (M6i: collection query list), finetune/ (M10t: config, Colab notebook, data), evaluation/ (M13)
rubrics/             versioned rubric files, one per dimension
config/              verdict.yaml: weights, thresholds, gates (becomes a ConfigMap)
eval/                retrieval/ (snapshot, 26 queries, baseline, CI gate), verdict/ (labelled set), datasets/
tests/               contracts/ (schemas), service_tests/ (gateway API, auth, runs, health), storage_tests/ (M2), orchestrator_tests/ (M3), tools_tests/ (M5), scouts_tests/ (M4), kb_tests/ (M6/M6i), analyst_tests/ (M7), ideation_tests/ (M8 + Discover end to end), validation_tests/ (M9, M10, M10t)
scripts/             dev.py (run everything locally), build_images.sh, push_images.sh, smoke_test.sh, check_eval.sh, create-test-db.sql,
                     k8s_deploy.sh, k8s_secrets.sh, k8s_model_import.sh, k8s_smoke.sh, k8s_eval.sh, jenkins_up.sh
k8s/                 Kustomize manifests for namespace idea-validator (apps, data, jobs, network, autoscaling); see k8s/README.md
jenkins/             Jenkins image, configuration as code and plugin list; see jenkins/README.md
.github/workflows/   ci.yml (lint, types, tests; retrieval quality gate; UI checks; image build + Trivy scan; Kubernetes manifest validation)
```

## Prerequisites

- Python **3.12**
- Git and, optionally, GitHub CLI (`gh`)
- Node 20+ for the web UI
- For the container stack, Kubernetes and Jenkins: Docker (Docker Desktop), `kubectl`, `k3d` and a bash shell (Git Bash or WSL) for the scripts. k3d is used because its k3s cluster enforces NetworkPolicy.

## Run the whole system (web UI + every module)

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt -r requirements-kb.txt
copy .env.example .env                       # add GROQ_API_KEY and PRODUCTHUNT_TOKEN (optional)
.venv\Scripts\python scripts\dev.py setup     # once: knowledge base, niche analysis, UI packages (needs Node 20+)
.venv\Scripts\python scripts\dev.py start     # starts M6-M13, the gateway and the UI, waits until healthy
# open http://localhost:5173
.venv\Scripts\python scripts\dev.py status
.venv\Scripts\python scripts\dev.py stop
```

- **Ports:**
  - UI: 5173
  - Gateway: 8001 (`/docs`)
  - M6–M13: 8006–8013. The M13 dashboard is at http://localhost:8013/dashboard.
- **Logs:** `.run/logs/`. See [docs/m1-ui-integration-delivery.md](docs/m1-ui-integration-delivery.md).

## Local development (lightweight)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                    # optional; empty values mean "use the default"

# Default: SQLite file ./local-dev.db (tables created at startup), in-memory
# cache, random JWT secret (tokens reset on restart). Agents are mocks.
uvicorn services.gateway.main:app --reload --port 8001
# open http://localhost:8001/docs   (all API contracts)
# curl http://localhost:8001/health  /ready  /metrics
```

Any other module runs the same way, for example `uvicorn services.verdict.main:app --port 8011`.

A quick try-out of the API (PowerShell):

```powershell
$t = (Invoke-RestMethod -Method Post http://localhost:8001/api/v1/auth/register -ContentType application/json -Body '{"email":"me@example.com","password":"long enough pw"}').access_token
Invoke-RestMethod -Method Put http://localhost:8001/api/v1/profile -Headers @{Authorization="Bearer $t"} -ContentType application/json -Body '{"hours_per_week":10,"weeks_available":12,"goal":"portfolio"}'
```

Then start a run: `POST /api/v1/validate` with `{"title": ..., "text": ...}`, poll `GET /api/v1/runs/{id}`, or follow `GET /api/v1/runs/{id}/events` (Server-Sent Events). Delete `local-dev.db` to start from scratch.

### With PostgreSQL and Redis

This is for a machine that can run them; it is not done on the dev laptop.

```powershell
docker compose up -d postgres redis
$env:DATABASE_URL = "postgresql+asyncpg://app:app@localhost:5432/idea_validator"
$env:REDIS_URL = "redis://localhost:6379/0"
$env:DB_AUTO_CREATE = "false"
alembic upgrade head                    # create the schema with migrations
uvicorn services.gateway.main:app --port 8001
```

The migration commands are listed in [docs/m2-storage.md](docs/m2-storage.md#migrations-alembic).

## Tests and checks

These are the same commands CI runs:

```bash
ruff check .
ruff format --check .
mypy
pytest                     # integration tests are skipped without real services
pytest eval/retrieval -q   # retrieval gate (needs requirements-kb.txt: models on CPU)
```

What runs where:

- **Always (CI and laptop):** the database tests run on SQLite. The cache tests run on an in-memory cache and on fakeredis, a Redis protocol emulator that is **not** a real server.
- **Real PostgreSQL / Redis tests** (`-m integration`) run only when `TEST_POSTGRES_URL` / `TEST_REDIS_URL` are set. See [docs/m2-storage.md](docs/m2-storage.md#integration-tests-for-the-machine-that-runs-the-infrastructure).

## Configuration

All settings come from environment variables. Kubernetes supplies the same names through ConfigMaps and Secrets (`k8s/config/app-config.yaml`, `scripts/k8s_secrets.sh`). [`.env.example`](.env.example) lists every name, without real values. **Never commit `.env` or any key or password.** `.gitignore` already excludes them.

| Variable | Meaning |
|---|---|
| `ENVIRONMENT` | development, test or production |
| `LOG_LEVEL`, `LOG_JSON` | log level, and JSON-lines output on stdout |
| `API_PREFIX` | public API version prefix (`/api/v1`) |
| `*_URL` | addresses of internal services, set at runtime and never hard-coded |
| `DATABASE_URL` | `postgresql+asyncpg://…` in production. Unset means the SQLite file `./local-dev.db` |
| `DB_AUTO_CREATE` | create tables at startup (SQLite dev only). Must be `false` in production, where Alembic owns the schema |
| `REDIS_URL` | `redis://…`. Unset means a process-local in-memory cache |
| `VERDICT_CACHE_TTL_SECONDS`, `RETRIEVAL_CACHE_TTL_SECONDS` | cache entry lifetimes (24 h and 1 h) |
| `JWT_SECRET` | token signing key, 32+ characters. Required in production; random per process in development |
| `JWT_EXPIRES_MINUTES`, `JWT_ISSUER` | token lifetime (60) and issuer |
| `TEST_POSTGRES_URL`, `TEST_REDIS_URL` | integration tests only (throwaway database, Redis DB 15) |
| `RUN_BUDGET_USD`, `RUN_BUDGET_TOKENS` | per-run budget. Above it, a run pauses and asks for approval |
| `AGENT_TIMEOUT_SECONDS`, `AGENT_MAX_ATTEMPTS`, `AGENT_RETRY_BACKOFF_SECONDS` | M3 agent-call timeout and retries |
| `SCOUTS_ENABLED` | `true` = Validate deep search runs the real scouts (internet via M5). Default `false` |
| `TOOL_LAYER_CONFIG` | path of the M5 allow-list config (default `config/tool-layer.json`) |
| `SCOUT_TOOLS_MODE`, `TOOLS_URL` | `inprocess` (laptop) or `http` (calls M5 at `TOOLS_URL`, as in Kubernetes) |
| `SCOUT_SNAPSHOT_PATH`, `SCOUT_TIMEOUT_SECONDS`, `SCOUT_MAX_ATTEMPTS` | scout card snapshot (`data/snapshots/cards.jsonl`), per-source timeout and attempts |
| `GITHUB_TOKEN`, `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `PRODUCTHUNT_TOKEN` | source API credentials, read **only** by M5 (Secrets in Kubernetes) |
| `ANALYST_ENABLED`, `ANALYST_URL`, `IDEATION_ENABLED`, `IDEATION_URL` | `true` = Discover uses the real M7 and M8 (default: mocks) |
| `LLM_ENABLED`, `LLM_PROVIDER`, `LLM_TOOLS_MODE`, `GROQ_MODEL`, `GROQ_API_KEY`, `GEMINI_MODEL`, `GEMINI_API_KEY` | M8's hosted model through M5 (Groq or Gemini). Keys are read **only** by M5. Off means rules |
| `VALIDATORS_ENABLED`, `VALIDATORS_URL`, `SCORER_URL` | `true` = Validate scores come from M9, which calls M10 (raise `AGENT_TIMEOUT_SECONDS` to about 120) |
| `SCORER_MODEL_URL`, `SCORER_MODEL_LABEL`, `SCORER_FALLBACK_ENABLED` | M10: the fine-tuned model server (llama.cpp) and the hosted fallback (Groq via M5) |
| `VERDICT_ENABLED`, `VERDICT_URL` | `true` = the real M11 (in-process when `VERDICT_URL` is empty) |
| `CRITIC_ENABLED`, `CRITIC_URL` | `true` = the M12 critic in the debate and challenge |
| `AGENTOPS_URL`, `TRACES_DIR` | where finished runs' traces go (the M13 service, or a local directory) |
| `KB_ENABLED`, `KB_URL` | `true` = Validate evidence search goes to M6. Default `false` (mock) |
| `VECTOR_STORE`, `CHROMA_HOST`, `CHROMA_PORT`, `CHROMA_PATH` | Chroma server (Kubernetes) or on-disk Chroma (laptop, CI) |
| `KB_EMBEDDER`, `KB_EMBEDDING_MODEL`, `KB_RERANKER`, `KB_RERANK_MODEL`, `KB_CANDIDATES`, `KB_RERANK_TOP` | M6 models and search sizes |

With `ENVIRONMENT=production`, the gateway refuses to start unless PostgreSQL, Redis and `JWT_SECRET` are set and `DB_AUTO_CREATE=false`.

The verdict rules (weights, thresholds, gates) live in [`config/verdict.yaml`](config/verdict.yaml).

## Git workflow

```
feature/<task> ──PR──▶ dev ──PR (release)──▶ main
```

- Work on a `feature/*` branch with one purpose and conventional commits (`feat(verdict): add duplicate gate`).
- Open the PR into **`dev`**. The other member reviews it, and the `CI` workflow must be green.
- When a complete version is ready, open a release PR from `dev` into **`main`**.
- `main` is protected: PR required, 1 approving review, the `lint-type-test` check must pass, no force pushes or deletions, and this also applies to admins.

## Deployment

The whole system runs on Kubernetes, one container per module. Docker builds the images, GitHub Actions checks every pull request, and Jenkins delivers merged code to the cluster. Details are in **[k8s/README.md](k8s/README.md)** (objects, measured requests and limits, tests) and **[jenkins/README.md](jenkins/README.md)**.

1. **Docker:** each module has a multi-stage, non-root Dockerfile with pinned versions and a `.dockerignore`, tagged by commit SHA. Images are scanned with Trivy in CI.
2. **Local dev stack:** `docker-compose.yml` (PostgreSQL and Redis) and `docker-compose.app.yml` (the whole system from the module images). For development and smoke tests only.
3. **Kubernetes** (k3d, namespace `idea-validator`):
   - A Deployment and Service per module, StatefulSets and PVCs for PostgreSQL and Chroma, and Redis.
   - CronJobs for the scouts and ingestion, and Jobs for migrations and evaluation.
   - ConfigMaps (verdict rules, tool-layer allow-list, budgets) and one Secret, probes on `/health` and `/ready`, and measured requests and limits.
   - An HPA on the gateway, and a default-deny NetworkPolicy with internet egress for M5 (`app=tools`) only.
   - Rolling updates with `maxUnavailable: 0`, and `kubectl rollout undo`.
4. **Jenkins:** the `Jenkinsfile` runs test, build, push, deploy, smoke test and, on the nightly timer, the evaluation Job. A failed smoke test rolls every Deployment back.

### Run it on Kubernetes

```powershell
# once: cluster and local registry (change the volume path to a folder on your machine)
k3d cluster create idea-validator --servers 1 --agents 0 --registry-create iv-registry:0.0.0.0:5055 `
  --port "8088:80@loadbalancer" -v "D:/Idea_Generator/k3d/storage:/var/lib/rancher/k3s/storage@server:0"
copy .env.example .env                           # add GROQ_API_KEY (and PRODUCTHUNT_TOKEN if you have one)
bash scripts/k8s_secrets.sh                      # creates the Secret app-secrets from .env (values never printed)

# build, push and deploy one commit
$TAG = git rev-parse --short=7 HEAD
bash scripts/build_images.sh $TAG localhost:5055
bash scripts/push_images.sh  $TAG localhost:5055
bash scripts/k8s_deploy.sh   $TAG                # applies k8s/, runs migrations, waits for every rollout

# once: the fine-tuned model (download the .gguf from Releases first) and the knowledge base
bash scripts/k8s_model_import.sh <path to scorer-lora-v1.Q4_K_M.gguf>
kubectl -n idea-validator create job ingest-seed --from=cronjob/ingest

# check
$env:BASE = "http://localhost:8088"; bash scripts/k8s_smoke.sh     # register, profile, Validate
kubectl get pods -n idea-validator
```

The UI is at http://localhost:8088 (`/` is the UI, `/api` is the gateway). Without the model file, M10 falls back to the hosted model and then to rules. The full command list, including the kubeconfig step, is in [k8s/README.md](k8s/README.md).

### Run Jenkins

```powershell
bash scripts/jenkins_up.sh      # builds the Jenkins image, starts it, writes the kubeconfig credential
# open http://localhost:8090  ->  idea-validator  ->  Build with Parameters (BRANCH = main)
```

Jenkins polls the repository every 2 minutes (a laptop can't receive GitHub webhooks) and adds the evaluation stage in its nightly run. It is a local, unsecured instance on `127.0.0.1` only; never expose it.

### Cluster checks

- **NetworkPolicy:** a request to `https://api.github.com` from the gateway pod is refused. The same request from the tools pod returns 200.
- **Rollout and rollback:** pointing `verdict` at a missing image leaves the new pod in ImagePullBackOff while the old pod keeps serving. `kubectl rollout undo deploy/verdict -n idea-validator` restores the previous image.

## Releases

Large files are not kept in git (`*.gguf` is ignored). They are attached to a GitHub Release instead:

| Asset | What it is |
|---|---|
| `scorer-lora-v1.Q4_K_M.gguf` | The fine-tuned scoring model (Qwen2.5-1.5B-Instruct, QLoRA, Q4_K_M). Import it with `scripts/k8s_model_import.sh`. |

Download it from the [latest release](https://github.com/Fahadshoaib1068/Idea-Generator-GO_NO-GO-/releases/latest). The fine-tuning data, settings and comparison are in [docs/m9-m10-validation-finetuning.md](docs/m9-m10-validation-finetuning.md).

## Team

- Fahad ([@Fahadshoaib1068](https://github.com/Fahadshoaib1068)): repository owner and developer; reviews and merges pull requests into `dev`, manages branch protection and releases to `main`
- Jahanzaib ([@jahanzeb-niazi](https://github.com/jahanzeb-niazi)): developer

AI coding tools are used and logged in [docs/ai-usage-log.md](docs/ai-usage-log.md).
