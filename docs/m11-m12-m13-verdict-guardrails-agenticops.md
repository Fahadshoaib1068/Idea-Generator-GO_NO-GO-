# M11 Verdict Engine, M12 Critic and Guardrails, M13 AgenticOps

## M11 Verdict Engine (`services/verdict/`)

Plain Python with no model, so the same input always gives the same output. The rules live in `config/verdict.yaml` (a ConfigMap, version `w1`). Endpoints: `POST /verdict`, `POST /whatif` and `GET /rules`.

| Step | Rule (Description Section 5) |
|---|---|
| Gates, in order | **Evidence** (3+ sources on 2+ platforms, else INSUFFICIENT_EVIDENCE). **Feasibility** (effort ≤ hours × weeks × team, else NO-GO with the hours gap). **Risk** (no blocker, else NO-GO naming it). **Duplicate** (no same-user clone unless differentiation ≥ 3, else NO-GO naming the product). A failed gate leaves later gates `not_evaluated`. |
| Score | Σ weight × score ÷ 5, using the goal preset weights |
| Confidence | 0.7 × mean confidence + 0.3 × min(1, sources ÷ 5). Below 0.5 means INSUFFICIENT_EVIDENCE. |
| Thresholds | GO needs ≥ T_go (70) and no floored dimension below 1.5. ≥ T_no (50), or a floor breach, gives PIVOT (weakest named). Below 50 is NO-GO. |
| Sensitivity | 14 runs: each weight ±20 % with the difference shared in proportion, plus the least confident score ±1. Any flip gives **BORDERLINE**, and the reasons list what flips it. |
| What would make GO | The smallest single-score raise (0.5 steps) that reaches a **stable** GO. A borderline GO gets the change that makes it stable. A failed gate gets the change that clears it (e.g. "cut the scope by 60 hours"). |

**It reproduces the worked example (Section 5.4) exactly:**
- The example scores give **70.5, GO**.
- Feasibility weight 25 → 20 gives **69.87, PIVOT**, so the verdict is **BORDERLINE**.
- The suggested fix, "raise competition from 2 to 3", gives **73.5**, a stable GO.

**Orchestrator changes:**
- The stability step now runs for every verdict, so a GO can be BORDERLINE (before, it ran only for non-GO).
- The challenge arithmetic (0.5 per accepted objection, max 1.0, confidence −0.1) is read from the same ConfigMap.
- `VERDICT_ENABLED=true` uses the real engine, in-process or at `VERDICT_URL`.

## M12 Critic and Guardrails (`services/critic/`)

- **Claim check** (`POST /check`): a claim is supported only if it cites evidence, every cited id is real (given, or found in M6 `GET /cards/{id}`), its content words appear in that evidence, and nothing involved is instruction-like.
- **Injection defence**: claims and evidence go through the M5 sanitiser's detector. A hit makes the claim unsupported and sets `injection_detected`.
- **Input rail**: the gateway checks the student's title, idea text, niche wish and answers before any agent sees them. Prompt injection or a pasted secret gets **422 `input_rejected`**. The same check is at `POST /rail`.
- **Approval above budget**: M3's budget check now uses M12's `requires_approval` policy. A step that would pass the budget pauses for approval (Phase 3 flow).
- **Switching it on:** `CRITIC_ENABLED=true` makes the debate and challenge critics use M12 instead of the mock.

## M13 AgenticOps (`services/agentops/`)

| Capability | Where |
|---|---|
| **Tracing per run** | Every finished run exports its trace records to M13 (`AGENTOPS_URL` → `POST /trace`, or `TRACES_DIR`), one `traces/<run_id>.jsonl` per run. `GET /runs/{id}/trace`. |
| **Replay** | M11 steps are traced with their full input and output. `python -m services.agentops.replay <run_id>` (or `GET /runs/{id}/replay`) feeds the recorded inputs to the engine again and checks every verdict matches. No model is called. |
| **Budgets** | M3 enforces `RUN_BUDGET_USD` and `RUN_BUDGET_TOKENS` with the M12 approval policy. Approvals are counted on the dashboard. |
| **Prompt and rubric registry** | `GET /registry` lists the version and hash of every rubric, scorer prompt, agent prompt and the verdict rules. `config/registry.lock.json` is the reviewed state. A text change under the same version is reported in `changed_without_new_version`. `python -m services.agentops.registry` refreshes the lock after a deliberate new version. |
| **Evaluation harness** | `python -m services.agentops.evaluate --labelled <file>` runs Validate on labelled ideas. It reports agreement, the confusion matrix, **false GO** separately, and behaviour checks (finished, evidence cited, budget kept, tools used, injection resisted). Questions are answered and expensive steps declined automatically. |
| **Drift report** | `python -m services.agentops.drift` (after ingestion) reports freshness, niche coverage and the verdict-distribution shift (total variation, alert above 0.2). Output goes to `eval/results/drift/<date>.json`. |
| **Dashboard** | `GET /dashboard` (HTML) and `/metrics`: cost per verdict, mean latency per agent, cache hit rate, fallbacks, approvals and errors. |

**Measured here:**
- **Drift report on the live knowledge base:** 5,273 cards, 100 % fetched in the last 30 days, 51 niches (13 with gaps), 0 cards without a niche. There are no stored verdicts yet, so there is no shift to report.
- **Evaluation harness on the 5 behaviour scenarios** (`eval/verdict/scenarios.jsonl`, tested): every behaviour check passes, and the poisoned idea is blocked by the input rail.

## Honest gaps

- **The human-labelled verdict set (Guide Section 10) doesn't exist yet.** Both members must write it: ideas, profiles and a human verdict, noting who labelled what. `eval/verdict/scenarios.jsonl` holds behaviour scenarios with no human verdicts, so no confusion matrix or threshold tuning has been reported.
- The harness and drift jobs run as Kubernetes Jobs/CronJobs and nightly from Jenkins in the platform phase. For now they are CLI commands.
- The dashboard is a simple HTML page reading the trace store. Prometheus and Grafana are optional (Guide Section 7).

## Tests

- `tests/verdict_tests` (24): every gate and its edge, gate order, thresholds at 70/50 (±0.05), the floor (and learning without one), confidence below 0.5, custom thresholds, 14 sensitivity runs, what-if for PIVOT and gates, the worked example, determinism, the config and the service.
- `tests/agentops_tests` (10):
  - M12: the claim check (real, unknown, unrelated, uncited, KB lookup), injection in a claim or in evidence, the rail and approval policy, the gateway's 422, the service and metrics.
  - M13: the trace store and export, a summary with the verdict, replay matches, path-safety, the service and dashboard, registry change detection, the harness on scenarios (including a labelled confusion row), the drift report and total variation.
