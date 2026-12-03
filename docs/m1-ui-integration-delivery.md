# M1 Web UI, full integration and delivery (Phase 9)

## Run the whole system on this PC

```powershell
# once (builds the knowledge base if missing, runs the niche analysis, installs UI packages)
.venv\Scripts\python scripts\dev.py setup
# start every module + the web UI (waits until all are healthy, ~1 min)
.venv\Scripts\python scripts\dev.py start
# open http://localhost:5173
.venv\Scripts\python scripts\dev.py status
.venv\Scripts\python scripts\dev.py stop
```

| Process | Port | Notes |
|---|---|---|
| UI (Vite) | 5173 | calls only the gateway; `/api` is proxied to 8001 |
| M1 gateway | 8001 | `/docs` lists every endpoint |
| M6 kb | 8006 | real knowledge base (`data/kb-full.db`, `data/chroma`), MiniLM + cross-encoder |
| M7 analyst | 8007 | 51 niches, gaps |
| M8 ideation | 8008 | Groq via in-process M5, rules when rate-limited |
| M9 validators | 8009 | calls M10 |
| M10 scorer | 8010 | no fine-tuned model yet → Groq fallback → M9 rules |
| M11 verdict | 8011 | deterministic engine |
| M12 critic | 8012 | claim checks with M6 lookups |
| M13 agentops | 8013 | traces in `traces/`, dashboard at `/dashboard` |

- **Logs:** `.run/logs/<module>.log`.
- **Keys:** `GROQ_API_KEY` and `PRODUCTHUNT_TOKEN` are read from `.env` and given only to the processes that need them.
- **Rate limits:** the Groq free tier answers 429 often. Model hosts then fail fast (5 s cap on `Retry-After`) and the agents use their rules, so runs still finish.

## Screens (Description Section 2)

| # | Screen |
|---|---|
| U1 | **Sign up / log in**, **profile** (skills, interests, hours, weeks, team, goal, compute, total hours) |
| U2 | **Discover**: niche wish (optional), number of ideas → ranked ideas with verdict, score, short reason and gap evidence |
| U3 | **Live run view**: every agent start and finish, tool calls, spend so far (SSE read with `fetch`, because `EventSource` cannot send the token) |
| U4 | **Approval prompt**: the cost, the remaining budget, then Approve or Decline |
| U5 | **Validate** with **clarifying questions** answered inline |
| U6 | **Verdict card**: verdict, BORDERLINE or STABLE, score, confidence, thresholds, gates, six scores with weights, confidence, reasons, rubric and model, and **evidence links** (`[card name · source]`, resolved through `GET /cards/{id}`) |
| U7 | **What would make this GO?**: each suggested change has **Apply**, plus a free-text change. Either one creates **version N+1** and re-validates (`POST /ideas/{id}/whatif`) |
| U8 | **Challenge** on any score: the critic re-checks the claim against its evidence, **defends** it or **removes** it (score −0.5, M11 decides again) |
| U9 | **History** of ideas and versions; **compare** two ideas on all six dimensions |
| U10 | **INSUFFICIENT EVIDENCE** card: states what was missing and that the engine does not guess |

## Checked end to end on this PC (2026-12-02, real modules, Groq + rules)

- **Sign up and profile:** saved (python, react; 10 h × 12 weeks × team of 2).
- **Validate** "Invoice chaser for freelancers":
  - The live view showed the clarifier, KB search and the four scorers in parallel.
  - Result: **GO, 80.5, confidence 0.89, STABLE (0 of 14 flips)**, all gates passed.
  - The six scores came from `openai/gpt-oss-20b` through M10's hosted fallback and cite real cards (Product Hunt, GitHub, HN).
- **Challenge** on differentiation: **defended** ("shared terms: payment, planbrix, reminders").
- **What-if** "focus only on freelance designers and add a client payment portal": **version 2, GO 86.5**.
- **Discover** "task management":
  - The first try **failed**. The Skeptic waited on Groq 429s longer than the M8 client's 90 s timeout.
  - Fixed in two parts:
    - Model hosts now cap `Retry-After` at 5 s.
    - While a model host is still paused by an earlier 429, M5 refuses the call at once. Before, the next call queued for about 4 minutes.
    - The agents then use their rules. The client timeout is 240 s.
  - **Re-run: succeeded in 47 s.**
    - The **approval prompt** came up for deep search ($0.06 against $0.05 left) and was approved.
    - Two ranked ideas: "Kanban Focus Mode" **GO 78.0**; "MicroKanban" **INSUFFICIENT_EVIDENCE**, with the evidence gate's reason "10 sources on 1 platform; needs 3 sources on 2 platforms".

## Gateway additions

- `POST /ideas/{id}/whatif` and `POST /ideas/{id}/challenge`: the last two contract endpoints, no longer 501.
- `GET /cards/{id}`: evidence links. The browser never calls M6.
- **Rate limits:** POST and PUT are capped per client per minute (`GATEWAY_RATE_LIMIT_PER_MINUTE`), with 429 and `Retry-After`. Reads and the event stream are not limited.
- **CORS** for the UI origin (`GATEWAY_CORS_ORIGINS`).
- The **input rail** also checks what-if changes and challenge claims.

## Delivery (no Kubernetes yet)

- **Images:**
  - One `Dockerfile` per module (`services/<m>/Dockerfile`, 12 of them): multi-stage, `python:3.12.8-slim-bookworm`, non-root uid 10001, pinned requirements, a `HEALTHCHECK`.
  - The root `.dockerignore` keeps data, keys and tests out.
  - The UI image is built with `node:22.12.0-alpine` and served by `nginx-unprivileged`. `/config.js` is written from `API_BASE` at start-up, so the API address is set at runtime.
- **GitHub Actions** (`ci.yml`):
  - `lint-type-test`, `retrieval-gate`
  - **`ui`**: type check, 9 component tests, production build
  - **`docker`**: a matrix of 13 images, tagged by commit SHA, scanned by **Trivy** (fails on fixable CRITICAL)
- **Jenkinsfile:** checkout → test → build (tag = commit SHA) → push (registry credential) → **smoke test** (`docker-compose.app.yml` + `scripts/smoke_test.sh`: register, profile, Validate) → deploy (only when `DEPLOY_TO_K8S=true`, platform phase) → nightly **eval** (`scripts/check_eval.sh`). Polls SCM every 2 min.
- **Not built on this PC:** the C: drive has about 1.7 GB free, so Docker images are built by GitHub Actions only.

## Not yet (platform phase)

- Kubernetes manifests, NetworkPolicy, Ingress, HPA, rollout and rollback, and the Jenkins deploy stage against a cluster.
- Running Jenkins itself (a container with Docker access).
