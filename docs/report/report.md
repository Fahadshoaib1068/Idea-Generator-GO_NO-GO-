# Idea Generator with GO / NO-GO: project report

CS4032 Software Construction and Development, semester project. Group: Fahad (`Fahadshoaib1068`) and Jahanzaib (`jahanzeb-niazi`).
Repository: https://github.com/Fahadshoaib1068/Idea-Generator-GO_NO-GO-

> **Final (2026-12-03).**
> - The verdict labels, hand checks and retrieval review were recorded by both members on 2026-12-02, starting from AI drafts (Sections 3.5, 4 and 5).
> - The screenshots (taken by the members) appear as figures next to the section they support; the Word version is `docs/report/report.docx`.

## 1. Summary and changes from the given architecture

The system helps a student choose a project.
- **Discover:** from a profile, it proposes ideas built from gaps in real data.
- **Validate:** for an idea, it returns **GO, PIVOT, NO-GO or INSUFFICIENT EVIDENCE**, with the evidence behind every score, what would change the verdict, and how stable it is.

Everything in Description Section 2 (U1–U10) works end to end in the web UI. The verdict always comes from a deterministic engine (M11), never from a language model.

**Changes from the architecture in the description, and why:**

| Change | Reason |
|---|---|
| M3 (orchestrator) runs as a library inside the M1 gateway process, not as its own container | Runs, events and approvals share one state store. The orchestrator's state machines are still a separate package with their own tests. |
| The hosted model is Groq `openai/gpt-oss-20b`, not Gemini | Google's free tier refused our keys (PERMISSION_DENIED). Groq is free and reached through M5 like any other host (ADR 0008). |
| Reddit is implemented but not live; the three live sources are Hacker News, GitHub and Product Hunt | Reddit needs app credentials we did not get in time. The connector and its tests exist. |
| Model hosts fail fast on HTTP 429 (5 s cap) and agents use their rubric rules | Free-tier rate limits otherwise blocked runs for minutes (Section 3.4). |
| The evidence gate counts only *relevant* hits (cross-encoder score above -7) | M6 always returns top-k hits, so every idea looked well-evidenced (Section 3.5). |

## 2. Modules and architecture


Figure 1 (the module diagram) is in `docs/architecture.md`. There are 13 deployable services, each with its own Dockerfile, plus jobs: UI, gateway (M1 + M3), scouts (M4), tools (M5), kb (M6 and M6i), analyst (M7), ideation (M8), validators (M9), scorer (M10), verdict (M11), critic (M12) and agentops (M13).

| Module | What we built |
|---|---|
| M1 | React + Vite + TypeScript UI (screens U1–U10, live events over SSE read with `fetch`, runtime `/config.js`, 9 component tests). FastAPI gateway: Argon2id + JWT, rate limits, CORS, an input rail. |
| M2 | Postgres models with Alembic migrations 0001–0003, layered routes → services → repositories. Redis cache whose keys include the profile and rubric versions; cache hits shown on the card. |
| M3 | Discover and Validate as state machines: parallel scorers, retries and timeouts, a per-run budget (cost, tokens, steps, pages) that stops and asks the user, re-run of only what changed, and a trace for every decision. |
| M4/M5 | Official-API scouts (HN, GitHub, Product Hunt), on demand and as a CronJob. M5 is the only exit: allow-list, robots.txt, per-domain rate limits, Retry-After handling, cache, and a sanitiser that strips instructions aimed at models. |
| M6/M6i | 5,273 cards. Hybrid search: MiniLM vectors in ChromaDB + BM25, rank fusion, then a cross-encoder reranker; filters by date, source and niche; citable ids `card_x#cN`. |
| M7 | 51 named niches from k-means on embeddings with TF-IDF names, monthly series, rising / flat / saturated labels, and 17 evidence-backed gaps. |
| M8 | Ideator, Gap Analyst and Skeptic debate for at most 3 rounds. Every idea cites gap evidence; ideas defeated with evidence are dropped. |
| M9/M10 | Four scorers with their own rubrics: computed features plus a model judgment that must cite shown evidence ids, or the scorer abstains. M10 serves the fine-tuned model, validates the JSON, retries once, then falls back to the hosted model. |
| M11 | Gates, weighted score, confidence, thresholds, 14-run sensitivity, what-would-make-GO. Rules in `config/verdict.yaml` (a ConfigMap). |
| M12 | Claim check against evidence, injection defence, the input rail, approval above budget. |
| M13 | JSONL traces with replay, a prompt and rubric registry with a lock file, the evaluation harness, drift reports, and a dashboard reading `/metrics`. |

## 3. Verdict design

### 3.1 Gates, score and confidence

Gates are checked in the order of Description Figure 4: evidence (3+ sources on 2+ platforms), feasibility (estimated effort fits the student's hours), risk (no legal or safety blocker) and duplicate (no same-user clone unless differentiation is 3 or more). A failed gate decides the verdict.

After the gates, the six 0–5 scores are weighted by the goal preset and scaled to 0–100. Confidence = 0.7 × mean confidence + 0.3 × min(1, sources / 5); below 0.5 the verdict is INSUFFICIENT EVIDENCE.

### 3.2 Weights and thresholds

We kept the description's presets: startup 25/20/20/15/15/5, portfolio 15/15/15/25/10/20 and course project 10/10/15/35/10/20. The starting values are T_go 70, T_no 50 and floor 1.5. Tuning results are in Section 3.5.

### 3.3 Rubrics

There is one versioned file per dimension (`rubrics/<dimension>@v1.yaml`). Each has anchors for every score from 0 to 5, the computed features it uses, an output schema and a worked example per level. Every verdict records the rubric set (`r1`), engine (`m11@v1`) and weights (`w1`) it used. The M13 registry lock fails a check if a rubric or prompt changes without a new version.

### 3.4 Worked example (Description Section 5.4, reproduced by a unit test)

**Setup.** Portfolio weights 15/15/15/25/10/20. Scores 3.5 / 2.0 / 3.0 / 4.0 / 3.5 / 4.5.

**Steps.**
1. The weighted score is 70.5, so the first result is **GO**.
2. Lowering the feasibility weight to 20 gives 69.9, which is PIVOT, so the card says **GO, BORDERLINE**.
3. The engine's "what would make this GO" is: raise competition 2 → 3. That gives 73.5, and 73.1 under the same weight shift, so it is a **stable GO**.

**In the live UI,** "Invoice chaser for freelancers" (portfolio, 2 people × 10 h × 12 weeks) got **GO 80.5, confidence 0.89, STABLE**. Applying a what-if made version 2, **GO 86.5**.

### 3.5 Tuning (Guide Section 10)

**Set.** 40 ideas: clear GO, clear NO-GO, borderline, thin evidence, one idea for two profiles, and two poisoned inputs.

> **Labels.** The ideas were first labelled with AI drafts. Both members then recorded their own verdicts for all 38 non-poisoned ideas, and these matched the drafts on every idea.

All 38 labelled runs finished within budget and cited evidence. Both injections were resisted.

| | Agreement | False GO (system GO, label NO-GO) |
|---|---|---|
| Before: starting rules and thresholds | 0.42 | 3 |
| After rule fixes | 0.50 | **0** |
| After rule fixes + tuned floor 2.5 | 0.55 | 0 |

**Before** (rows: label, columns: system):

| | GO | PIVOT | NO-GO | INSUFF. |
|---|---|---|---|---|
| GO | 10 | 0 | 0 | 0 |
| PIVOT | 11 | 1 | 1 | 0 |
| NO-GO | 3 | 2 | 5 | 0 |
| INSUFF. | 2 | 0 | 3 | 0 |

**After** (rule fixes, floor 2.5):

| | GO | PIVOT | NO-GO | INSUFF. |
|---|---|---|---|---|
| GO | 5 | 1 | 0 | 4 |
| PIVOT | 2 | 5 | 1 | 5 |
| NO-GO | 0 | 0 | 8 | 2 |
| INSUFF. | 1 | 1 | 0 | 3 |

**What tuning found.** Thresholds alone could not fix the "before" matrix: the PIVOT ideas scored as high as the GO ones. Reading the M11 inputs showed three rule faults, which we fixed:
- Every idea had "10 sources", because M6 always returns its top 10 hits.
- A self-driving car was estimated at 60 hours.
- Scraping private profiles passed the risk gate.

**We kept floor 1.5.** The tuned floor of 2.5 gains only 2 of 38 ideas with the same zero false GOs, and it would turn the description's worked example into PIVOT; the Guide warns against fitting the values tightly to a small labelled set. Details: `docs/verdict-tuning.md`.

## 4. Knowledge base

**Sources.** Official APIs only, through M5, over 50 collection queries:

| Source | Raw cards | After de-duplication | Chunks |
|---|---|---|---|
| Hacker News | 2,465 | 2,398 | 3,132 |
| GitHub | 2,245 | 2,227 | 4,653 |
| Product Hunt | 648 | 648 | 1,296 |
| **Total** | **5,358** | **5,273** (target 1,500 from 3 sources) | **9,081** |

**Retrieval quality.** 26 queries over a 547-card snapshot. The queries were AI-drafted, then reviewed card by card: 5 off-topic relevant cards were removed (`eval/retrieval/review.md`), and the baseline was re-measured.

| Configuration | recall@5 | recall@10 | MRR@10 |
|---|---|---|---|
| Vector only | 0.851 | 0.911 | 0.981 |
| Keyword (BM25) only | 0.827 | 0.844 | 0.907 |
| Hybrid (rank fusion) | 0.895 | 0.893 | 1.000 |
| **Hybrid + rerank (gated in CI)** | **0.892** | **0.919** | 0.981 |

**Drift report (2026-12-02):**
- Freshness: 100% of 5,273 cards were fetched in the last 30 days, from 3 sources.
- Coverage: 51 niches, 13 with gaps, 5,952 niche tags.

## 5. Fine-tuning

**Data.**
- 401 examples (idea, evidence, dimension) from 70 knowledge-base ideas, covering all six dimensions and all score levels (skewed towards 5).
- Labels were drafted by Groq under our rubrics. A label citing an id it was not shown was dropped.
- Split by idea 80/20: 319 train, 82 test.
- Hand checks: all 82 test rows were checked by the members (Fahad 30, Jahanzaib 52) on 2026-12-02, starting from an AI pre-check that suggested fixes for 32 rows (`jobs/finetune/data/handcheck.csv`).

**Settings.** Qwen2.5-1.5B-Instruct, 4-bit QLoRA with Unsloth on a free Colab T4: rank 16, alpha 16, learning rate 2e-4, 3 epochs, effective batch 16, cosine schedule, loss on the answer only. Final training loss 0.725. The model was exported as `scorer-lora-v1.Q4_K_M.gguf` (a release asset, not in git).

| Model (82 test examples) | MAE | within 1 | valid JSON | real evidence ids | latency |
|---|---|---|---|---|---|
| Base Qwen2.5-1.5B | – | 0.00 | 0.00 | 0.00 | 3.1 s (T4) |
| **scorer-lora@v1** | **1.46** | **0.63** | **1.00** | **1.00** | 1.4 s (T4) |
| scorer-lora@v1, GGUF Q4_K_M on laptop CPU | 1.59 | 0.56 | 1.00 | 1.00 | 11.9 s (CPU) |
| Hosted Groq gpt-oss-20b (78 answered, 4 rate-limited) | 1.13* | 0.73* | 1.00 | 0.86 | 3.4 s (API) |

**Which labels each row was scored against.**
- Rows 1–3 are scored against the draft labels.
- Rows marked \* are scored against the members' hand checks (all 82 test rows, run on 2026-12-03).

**Against the hand checks:**
- The fine-tuned model on CPU scores **MAE 1.77, within 1: 0.43**. The hand checks lowered 32 optimistic draft scores, and the model had learned that optimism.
- The hosted model agrees better (**within 1: 0.73**), but **14% of its answers cite an evidence id it was never shown**. The fine-tuned model never does.
- It is also free to run and needs no API quota, but it is 3.5 times slower on this laptop's CPU.

**Where fine-tuning did not help:** a Chromium fork, scored on feasibility for a student with 640 hours.
- The fine-tuned model gave **5** ("the effort fits within about 75% of available time"). The hand check says **1**.
- The computed effort feature had said 60 hours, because no scope words matched, and the model learned to trust that feature rather than judge the scope itself. The rule fix for whole-product scope (Section 3.5) corrects the feature, not the model's habit.

**Reading.**
- Fine-tuning made a small model follow the exact output format and the evidence rule every time. That was the Guide's goal: cheaper and more consistent, not smarter.
- Its scores agree only moderately with the labels, and it inherits the draft labels' skew towards 5 (Section 5).

## 6. AgenticOps results

| Item | Result |
|---|---|
| Tracing | Every agent step, tool call and model call writes a trace record under one run id; 127 runs were stored. `GET /runs/{id}/replay` re-runs a stored run's M11 steps from recorded inputs and reproduces every decision. |
| Budgets | Cost, tokens, agent steps and pages per run. Over a cap, the run stops and asks; 35 approvals were requested. |
| Registry | Prompts and rubrics are versioned; a lock file flags a change without a new version. |
| Evaluation harness | 40 labelled ideas (Section 3.5) plus behaviour checks: finished, evidence cited, budget kept, M11 used, injection resisted — all passed on every run. |
| Behaviour tests | Recorded model replies cover invalid JSON from a scorer, a tool timeout, an empty source and a poisoned page, without calling a model. |
| Dashboard | Cost per verdict $0.00048 (Groq free tier). 472 rule fallbacks, mostly from 429 rate limits. Latency per agent: the Skeptic is slowest at 3.8 s, M11 takes 30 ms. |

## 7. Platform

**GitHub.**
- `main` is protected: PR only, 1 review, admins included, no force pushes.
- **17 required checks:** lint and types, the unit tests (including M11), the retrieval gate, UI tests, Kubernetes manifest validation, and a Docker build plus Trivy scan for each of 13 images.
- The Trivy gate caught real CRITICAL CVEs in the pinned base images, now patched at build time.
- Every task has an issue (#10–#22), linked from its PR. The deliberate merge conflict is in PRs #24 and #25.

**Kubernetes** (`k8s/`, Kustomize, namespace `idea-validator`).
- **Cluster:** a single-node k3d cluster (k3s in Docker) with a local registry. All volumes and Docker data are on the D: drive.
  - It enforces NetworkPolicy (embedded kube-router), runs metrics-server for `kubectl top` and the HPA, and uses Traefik as the Ingress on http://localhost:8088.
- **Workloads:**
  - 12 Deployments (one per module, plus a llama.cpp server for `scorer-lora@v1`).
  - Postgres and Chroma StatefulSets with volumes; Redis.
  - CronJobs for the scouts and ingestion.
  - Jobs for migrations and evaluation.
- **Configuration:** ConfigMaps generated from `config/verdict.yaml` and `config/tool-layer.json`, so a rule change rolls out. One Secret, built from the developer's `.env`.
- **Probes and scaling:** startup, readiness and liveness probes everywhere. An HPA on the gateway, with a sticky cookie so a live run stays on its replica.
- **NetworkPolicy:** default-deny, then DNS, in-namespace traffic and the Ingress, plus internet egress only for `app=tools`.
- **Images:** every image is pinned to a commit SHA. The knowledge-base pod has its two models baked into the image, so it never downloads at runtime.
- **Data:** the knowledge base was loaded in-cluster by the ingestion job: 5,273 cards and 9,081 chunks, then M7's 51 niches.

**Requests and limits.**
- Measured with `kubectl top` after loading the data (table in `k8s/README.md`).
- Idle use is 1–9 millicores per service. Memory: about 500 Mi for the knowledge base (embedding and reranking models), about 780 Mi for the model server, and 40–95 Mi for the other services.
- Requests are set just above idle, so everything fits on a 4-thread laptop. Limits cover the peaks seen during ingestion and scoring.

**Tests on the cluster.**
- **NetworkPolicy:** `urllib.request.urlopen("https://api.github.com")` from the gateway pod gets *Connection refused*. From the tools pod it returns *200*.
- **Rollout and rollback:**
  - A release pointing `verdict` at a missing image leaves the new pod in ImagePullBackOff, and the old pod keeps serving (`maxUnavailable: 0`).
  - `kubectl rollout undo` restores the previous image.
- **Smoke test** (`scripts/k8s_smoke.sh`) through the Ingress: register, profile, Validate to a verdict, in about 2 minutes.

**Jenkins** (`jenkins/`, configuration as code, `JENKINS_HOME` on D:).
- Jenkins runs in a container that drives the host's Docker and reaches the cluster through a kubeconfig file credential.
- The `Jenkinsfile` stages: test (ruff, mypy, pytest) → build (13 images, tagged by commit SHA) → push → deploy (`scripts/k8s_deploy.sh`: migrations, then a rollout of every Deployment) → smoke test (a failure runs `kubectl rollout undo`) → nightly evaluation Job.
- It polls the repository every 2 minutes, because a laptop can't receive webhooks.
- **Runs (2026-12-03):** **run #10 is green**: test, build, push, deploy at tag `5c28b4e`, and the smoke test, in 32 minutes.
- **The failing runs before it were real:**
  - #3 and #6: dropped downloads (PyTorch, Docker Hub).
  - #5: a corrupted kubeconfig credential.
  - #7 and #9: smoke timeouts on the 4-thread CPU. The pipeline rolled the cluster back as designed.
  - #8: two kb pods starving each other.
  - Each was fixed in the repository. The CPU model server is now off by default on the laptop, and M10 falls back.

**Bugs the platform work found.**
- The service images were missing `httpx`, so 9 services crashed on start. CI only builds and scans the images; the cluster was the first place they started.
- Postgres was killed by its liveness probe during crash recovery.
- Jenkins built the wrong branch: a branch name with a slash was read as remote/branch.

## 8. Known limits and next steps

- **Labels:** the labelled verdict set is small (38 ideas) and started from AI drafts; a larger set labelled independently by each member would make tuning more reliable.
- **Rate limits and CPU:** Groq's free tier rate-limits heavily, so many live scores came from rubric rules. `scorer-lora@v1` now serves M10 in the cluster, but at about 12 s per score on CPU it often hits the scorer timeout and falls back too. A GPU node, or a smaller quantisation, would fix that.
- **Single node:** the cluster is one 4-thread laptop, so the HPA and rollouts are demonstrated, not load-tested. A live run is held in memory by one gateway replica, so sticky sessions are needed. Moving run state to Redis would remove that.
- **Knowledge-base gaps:** coverage is thin for some everyday ideas (study rooms, recipe planners), which become INSUFFICIENT EVIDENCE unless the user approves a deep search.
- **Competition score:** on crowded markets the rule score is too generous; the model judges it better.
- **Reddit:** needs credentials to become a fourth live source.

## Appendix A. Screenshots

| File | Caption |
|---|---|
| 01-protected-main.png | `main` protection: PR required, 1 review, 17 required checks, admins included |
| 02-pr-required-checks.png | A pull request (#23) with every required check green |
| 03-merge-conflict-pr.png | The deliberate conflict on README.md and its resolution (PRs #24, #25) |
| 04-actions-green.png | A green GitHub Actions run |
| 05-actions-failing.png | A failing run: Trivy blocked fixable CRITICAL CVEs |
| 06/07 | Jenkins green and failing runs (Kubernetes phase) |
| 08–11 | Pods running, rollout, rollback, NetworkPolicy test (Kubernetes phase) |
| 12-ui-profile.png | Profile with skills, hours, team and goal |
| 13-ui-discover.png | Discover: ranked ideas with verdicts |
| 14-ui-verdict-card.png | Verdict card: gates, six scores with evidence links, weights, confidence, stability |
| 15-ui-challenge.png | Challenge: the critic defends or removes a claim |
| 16-ui-whatif-v2.png | What-if applied: version 2 |
| 17-ui-insufficient.png | INSUFFICIENT EVIDENCE: what was missing, no guess |
| 18-trace.png | One run's trace records |
| 19-dashboard.png | M13 dashboard |
| 20-drift-report.png | Drift report on the knowledge base |
| 21-retrieval-result.png | Retrieval gate result |
| 22-finetune-comparison.png | Base vs fine-tuned comparison |
