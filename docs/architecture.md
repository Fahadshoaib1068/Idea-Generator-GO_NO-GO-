# Architecture

Idea Generator with GO / NO-GO is an interactive multi-agent system that helps a student choose a project. It has two workflows:

- **Discover.** From a profile, propose ideas and niches that fit, including new ideas built from gaps in the data.
- **Validate.** For an idea, return **GO, PIVOT, NO-GO or INSUFFICIENT EVIDENCE**, with the evidence, what would change it, and how stable it is.

## Core rules

1. **Each module is its own deployable unit.** It has its own Dockerfile and its own container on Kubernetes (namespace `idea-validator`).
2. **JSON everywhere, schemas defined once.** Every exchanged record is a Pydantic model in [`schemas/`](../schemas). Services import those models and never redefine them.
3. **Every service exposes `/health` and `/ready`**, plus `/metrics`, through the shared kit in [`services/common/`](../services/common).
4. **Only M5 reaches the internet.** A NetworkPolicy makes the scouts and everything else go through M5's allow-list, robots.txt check, rate limits, cache and sanitiser.
5. **No model decides a verdict.** Models produce evidence-backed scores. M11 is plain, deterministic Python that turns the scores into the verdict.
6. **Every score cites evidence ids** (`card_x#cN`) or abstains. This is enforced by `DimensionScore` itself.
7. **Everything is traced.** Every agent step, tool call and model call writes a `TraceRecord` to M13 under one run id.

## Modules

| Id | Module | Service dir | Responsibility | Interface |
|---|---|---|---|---|
| M1 | Web UI and API Gateway | `services/ui`, `services/gateway` | Only entrance: login, rate limits, input validation, chat, live progress, verdict card, approval prompt, history | Public API `/api/v1/*` |
| M2 | Profile, Session and Cache | Postgres + Redis, accessed through `services/storage` (models, migrations, repositories, cache). See [m2-storage.md](m2-storage.md) | Users, profiles, ideas, versions, runs. Cached verdicts and retrieval (key includes profile and rubric versions) | Repositories |
| M3 | Orchestrator | `services/orchestrator` ([m3-orchestrator.md](m3-orchestrator.md)) | Runs Discover and Validate as testable state machines. Parallel agents, retries, timeouts, budget stop and approval, re-run only what changed | Internal `/runs` |
| M4 | Scout agents | `services/scouts` ([m4-m5-scouts-tools.md](m4-m5-scouts-tools.md)) | Fetch new data from ≥3 sources on a schedule (CronJob) and on demand | Via M5 only |
| M5 | Tool Layer | `services/tools` ([m4-m5-scouts-tools.md](m4-m5-scouts-tools.md)) | Single controlled exit to the internet | `POST /fetch` |
| M6 | Knowledge Base (RAG) | `services/kb` | Hybrid search with reranking over idea cards, citation ids, freshness and coverage | `POST /search` |
| M6i | Ingestion jobs | `jobs/ingestion` | Dedupe, chunk, embed, index. ≥1,500 cards from ≥3 sources | CronJob |
| M7 | Niche and Trend Analyst | `services/analyst` | Clusters cards into named niches, monthly time series, rising / flat / saturated, gaps | Internal |
| M8 | Idea Generator agents | `services/ideation` | Ideator, Gap Analyst, Skeptic debate (≤3 rounds). Ideas cite gap evidence | Internal |
| M9 | Validation agents | `services/validators` | Four scorers in parallel, each with its own rubric, tools and output schema | Internal |
| M10 | Scoring Model | `services/scorer` | Fine-tuned 1B–3B LoRA model applying rubrics. Hosted fallback | `POST /score` |
| M10t | Fine-tuning pipeline | `jobs/finetune` | Offline data, training and evaluation | Scripts |
| M11 | Verdict Engine | `services/verdict` | Gates, weights, thresholds, confidence, sensitivity, what-would-make-GO. Rules in a ConfigMap ([`config/verdict.yaml`](../config/verdict.yaml)) | `POST /verdict`, `POST /whatif` |
| M12 | Critic and Guardrails | `services/critic` | Claim check against evidence, injection defence, input rail, approval above budget | `POST /check` |
| M13 | AgenticOps | `services/agentops`, `jobs/evaluation` | Tracing, budgets, prompt and rubric registry, evaluation harness, drift reports, dashboard | `POST /trace`, `GET /runs/{id}/trace` |
| M14 | Platform | `.github/workflows`, `Jenkinsfile`, `k8s/` | Protected main, PR checks, Jenkins delivery, one image per module, Kubernetes with rollout and rollback | — |

## Communication

```mermaid
flowchart LR
  B[Browser / M1 UI] -->|/api/v1| GW[M1 Gateway]
  GW --> PG[(M2 Postgres)]
  GW --> RD[(M2 Redis)]
  GW --> OR[M3 Orchestrator]
  OR --> AN[M7 Analyst]
  OR --> ID[M8 Ideation]
  OR --> VA[M9 Validators]
  OR --> VE[M11 Verdict Engine]
  OR --> CR[M12 Critic]
  ID --> KB[M6 Knowledge Base]
  VA --> KB
  VA --> SC[M10 Scorer]
  AN --> KB
  CR --> KB
  SCO[M4 Scouts] --> TL[M5 Tool Layer]
  OR -->|on-demand scout| SCO
  TL --> NET((Internet))
  SCO --> ING[M6i Ingestion] --> KB
  OR -. traces .-> OPS[M13 AgenticOps]
  VA -. traces .-> OPS
  ID -. traces .-> OPS
  TL -. traces .-> OPS
```

Solid arrows are requests and data. Dotted arrows are telemetry. The browser talks only to the gateway, and only M5 talks to the internet.

### Validate workflow (M3 state machine)

1. **Intake** (M1, M3): idea + profile. Ask a clarifying question only if the answer would change the result.
2. **Evidence** (M6, with M4/M5 on demand): retrieve cards and evidence items.
3. **Scorers** (M9 + M10): four scorers in parallel, each returning `DimensionScore` with evidence ids.
4. **Features** (M6, M7): computed numbers (sources, platforms, trend growth) attached to scores.
5. **Verdict** (M11): gates → weighted score → confidence → thresholds.
6. **Challenge** (M8 Skeptic, M12 Critic): accepted objections lower a score by 0.5 (max 1.0) and its confidence by 0.1.
7. **Stability** (M11): sensitivity runs (weights ±20%, weakest score ±1) and what-would-make-GO.
8. **Card** (M1, M13): verdict card shown. Trace and cost recorded.

### Discover workflow

Profile + niche wish → M7 picks niches and trends → M8 Ideator proposes ideas citing gaps → Gap Analyst adds complaints and missing features → Skeptic argues against each idea → M12 keeps only evidence-backed objections. The debate repeats for up to 3 rounds. Survivors go through Validate, and the result is a ranked list of verdict cards.

## Verdict decision (M11)

```
gates (in order): evidence (≥3 sources, ≥2 platforms) → INSUFFICIENT_EVIDENCE
                  feasibility (effort ≤ available hours) → NO-GO, hours gap stated
                  risk (no legal / safety blocker)        → NO-GO, blocker named
                  duplicate (no same-user clone unless differentiation ≥ 3) → NO-GO, product named
score       = Σ weight × score / 5                (0–100, weights from goal, sum 100)
confidence  = 0.7 × mean(dim confidence) + 0.3 × min(1, sources / 5); < 0.5 → INSUFFICIENT_EVIDENCE
verdict     = GO if score ≥ T_go and no floored dimension < floor
              PIVOT if T_no ≤ score < T_go or a floor breach (name weakest)
              NO-GO if score < T_no
stability   = BORDERLINE if any sensitivity run flips the verdict
```

Starting values: T_go 70, T_no 50, floor 1.5. They are tuned on the labelled set (Guide Section 10).

## Shared code

| Path | What |
|---|---|
| `schemas/` | All contracts: `StudentProfile`, `IdeaCard`, `EvidenceItem`, `DimensionScore`, `Verdict`, `TraceRecord`, plus API bodies in `schemas/api.py` |
| `services/common/` | Settings from env (`ServiceSettings`), JSON logging, error format, `/health` `/ready` `/metrics`, request-id middleware, `create_app()` |

## Branching and delivery

```
feature/* ──PR──▶ dev ──PR (release)──▶ main (protected)
```

- `feature/<phase-or-task>`: one purpose per branch, with conventional commits.
- `dev`: the integration branch. Feature PRs merge here, after review by the other member.
- `main`: complete versions only. It is protected: PR required, 1 approving review, the `lint-type-test` check must pass, no force pushes or deletions, and admins are included.
- The GitHub Actions `CI` workflow (`.github/workflows/ci.yml`) runs on every PR into `dev` or `main`. Jenkins delivers from `main` (platform phase).
