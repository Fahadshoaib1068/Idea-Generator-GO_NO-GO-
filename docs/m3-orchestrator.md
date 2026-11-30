# M3: Orchestrator

The orchestrator runs the **Discover** and **Validate** workflows (Description Sections 3.1 and 3.2) as explicit state machines. It calls the other modules through small interfaces, enforces the budget, retries and timeouts, pauses for the user's answers and approvals, and records a trace of every decision.

**It never decides a verdict.** It collects scores and features and asks the Verdict Engine (M11).

| File | What |
|---|---|
| [`services/orchestrator/agents.py`](../services/orchestrator/agents.py) | Interfaces (Protocols) for M6, M7, M8, M9/M10, M11 and M12 |
| [`services/orchestrator/mocks.py`](../services/orchestrator/mocks.py) | **Mock** implementations of those interfaces (see "Real vs mocked") |
| [`services/orchestrator/runtime.py`](../services/orchestrator/runtime.py) | Run and stage state machines, budget, retry policy, `StageRunner`, events, traces |
| [`services/orchestrator/workflows.py`](../services/orchestrator/workflows.py) | `ValidatePipeline`, `DiscoverWorkflow`, the challenge rule, `StageMemo` |
| [`services/orchestrator/service.py`](../services/orchestrator/service.py) | `Orchestrator`: start, background execution, pause and resume, persistence via M2 |
| [`services/gateway/routes/runs.py`](../services/gateway/routes/runs.py) | Public endpoints: `/discover`, `/validate`, `/runs/{id}`, `/events`, `/answer`, `/approve` |

## Run state machine

`RunState` comes from the shared API schema. Any transition outside this table raises `InvalidTransitionError`.

```
queued ──▶ running ──▶ succeeded
   │         │ ├────▶ failed
   │         │ ├────▶ cancelled
   │         │ ├────▶ waiting_for_answer ───(POST /answer)───▶ running
   │         │ └────▶ waiting_for_approval ─(POST /approve)──▶ running
   └────────────────▶ cancelled
```

- `succeeded`, `failed` and `cancelled` are terminal.
- The waiting states can also go to `cancelled`.
- A **declined** approval cancels the run, except for the optional deep search: declining that one only skips it (see "Budget").

## Validate stage machine

```
start → intake ─┬─▶ evidence ─┬─▶ deep_search ─┐
                │             └────────────────┴─▶ scoring → features → verdict ─┬─▶ challenge → stability → card → done
                └─(verdict cache hit)───────────────────────────────────▶ verdict ┴─▶ card (cache hit or INSUFFICIENT_EVIDENCE)
```

| # | Stage | Module | What happens |
|---|---|---|---|
| 1 | intake | Clarifier | Asks a question only when the answer would change the result (U5). The run pauses in `waiting_for_answer`. The answer is appended to the idea text, and the version is stored after intake |
| | (cache) | M2 | If profile, rubric, weights, engine and idea version are all unchanged, the cached verdict is returned (`cache_hit=true`) |
| 2 | evidence | M6 search | Retrieves evidence items with ids |
| 2b | deep_search | M4/M5 via M6 | Only when evidence is thin (< 3 sources or < 2 platforms). Expensive: if it would exceed the budget, the run asks for approval |
| 3 | scoring | 4 × M9 (+M10) | **Four scorers in parallel** (`asyncio.gather`), each with its own timeout and retries: demand/pain, competition + differentiation, feasibility + learning (the profile-dependent one), and risk |
| 4 | features | code | `n_sources` and `n_platforms` are computed from the evidence. The scorers report `estimated_effort_hours`, `risk_blocker` and `duplicate_product` |
| 5 | verdict | **M11** | `VerdictRequest` → `Verdict`. The engine decides |
| 6 | challenge | M8 Skeptic + M12 Critic | The skeptic objects to scores, and the critic keeps only evidence-backed objections. Each accepted objection lowers that score by 0.5 (max 1.0) and its confidence by 0.1 (Section 5.3). Then M11 is asked again |
| 7 | stability | **M11** `/whatif` | For a result that isn't GO, the engine returns `what_would_make_go`. Sensitivity is part of M11's verdict |
| 8 | card | M2 | The verdict is stored (`verdicts`, `dimension_scores`) and cached, and a `result` event is emitted |

## Discover stage machine

```
start → request → niches → [ ideator → gap_analyst → skeptic → debate_critic ] × up to 3 → final_critic → validate → result → done
```

- **niches** (M7): picks niches and trends from the profile and the niche wish.
- **Debate round** (M8 + M12): the ideator proposes ideas (round 1) or revises the survivors. The gap analyst attaches gap evidence. The skeptic objects, and the critic checks each objection.
  - An idea hit by an **evidence-backed objection is dropped**. This is traced as `idea_dropped`.
  - An objection with no evidence is discarded, and the idea stays.
- **Round limit:** the debate ends as soon as a round defeats nothing. It is capped at **3 rounds** (`MAX_DEBATE_ROUNDS`, traced as `debate_round_limit`).
- **final_critic**: drops any survivor whose gap claim is not backed by evidence.
- **validate**: up to `max_ideas` survivors each go through the full Validate pipeline (stored as `source="generated"`), sharing the run's budget.
- **result**: ideas are ranked GO, then PIVOT, then INSUFFICIENT_EVIDENCE, then NO-GO, and by score within each label.

## Agent interfaces

| Interface | Module | Methods |
|---|---|---|
| `NicheAnalyst` | M7 | `select_niches(profile, niche)` |
| `Ideator` | M8 | `propose(profile, niches, survivors, round_no, max_ideas)` |
| `GapAnalyst` | M8 | `enrich(ideas)` |
| `Skeptic` | M8 | `object_to_ideas(ideas)`, `object_to_scores(text, scores)` |
| `Critic` | M12 | `check(CheckRequest) → CheckResponse` (the shared `/check` contract) |
| `Clarifier` | intake | `questions(text, profile)` |
| `EvidenceRetriever` | M6 (+M4/M5) | `search(SearchRequest) → SearchResponse` (the shared `/search` contract), `deep_search(...)` |
| `Scorer` ×4 | M9 (+M10) | `score(text, profile, evidence, features) → [DimensionScore]`. Each declares `dimensions` and `uses_profile` |
| `VerdictEngine` | M11 | `verdict(VerdictRequest)`, `whatif(EngineWhatIfRequest)` (the shared `/verdict` and `/whatif` contracts) |

- Every call returns `AgentReply(value, Usage(cost_usd, tokens_in, tokens_out, model))`.
- A failure raises `TransientAgentError` (retried) or `AgentError` (not retried).
- To plug in a real module, write a client class with the same methods and pass it in `AgentSet`. Nothing else changes.

### Real vs mocked (Phase 3)

| Component | Status |
|---|---|
| Orchestrator, state machines, budget, retries, timeouts, approvals, events, traces | **Real** |
| M2 storage: runs, ideas, versions, verdicts, approvals, trace index, verdict cache | **Real** (SQLite in tests, PostgreSQL in production) |
| M6 search, M7, M8 (ideator, gap analyst, skeptic), clarifier | **Mock** (`mocks.py`) |
| Deep search (on-demand scouting) | Mock by default. **Real M4 scouts through M5** with `SCOUTS_ENABLED=true` (Phase 4) |
| M9 scorers / M10 model | **Mock**: deterministic formulas, not model judgement |
| M11 Verdict Engine | **Mock** `MockVerdictEngine`, implementing the published starting rules (gates, preset weights, T_go 70, T_no 50, floor 1.5, confidence formula). It has no sensitivity runs. It will be replaced by the real deterministic engine |
| M12 Critic | **Mock**: an objection is supported when it cites evidence ids that exist |

The mocks behave as follows, so demos and tests are repeatable:

- Ideas containing "obscure" find thin evidence, which triggers the deep search and the approval.
- Ideas with fewer than 6 words trigger a clarifying question.
- Discover ideas titled "Clone" are defeated by the skeptic.

## Parallel execution, retries and timeouts

- The four scorers run concurrently, and a test asserts all four are active at once.
- Every agent call goes through `StageRunner.call`:
  - `asyncio.wait_for` enforces `AGENT_TIMEOUT_SECONDS` (default 10 s).
  - `TimeoutError` and `TransientAgentError` are retried up to `AGENT_MAX_ATTEMPTS` (default 3), with exponential backoff starting at `AGENT_RETRY_BACKOFF_SECONDS` (0.2 s, ×2).
  - Each failed attempt writes a trace record with `retries` and `error`.
  - `AgentError` is not retried.
- **Failure policy:**
  - A scorer that still fails after its retries **abstains** (`abstained=true`, confidence 0) and the run continues. M11 sees the lower confidence and may answer INSUFFICIENT_EVIDENCE.
  - Any other stage failure ends the run as `failed`, with `error` set and an `error` event.

## Budget, approval and resume

- Each run has a budget: `RUN_BUDGET_USD` (default 0.05) and `RUN_BUDGET_TOKENS` (50,000).
- **Before** each agent call, the runner checks whether `spent + estimated_cost` would exceed the limit. If it would, the run:
  1. records an `ApprovalRequest` (in the `approvals` table, *before* announcing the wait),
  2. sets `pending_approval`, which includes `estimated_cost_usd` and `budget_remaining_usd`,
  3. emits `approval_required`,
  4. moves to `waiting_for_approval` and stops.
- `POST /runs/{id}/approve`:
  - With **approve**, the budget is extended by that amount, the decision is stored, and the run resumes.
  - With **decline**, the deep search is skipped (the engine then decides with the evidence it has). Any other step cancels the run.
- **Resume replays the workflow from the top.** Every completed stage stored its result in `ctx.completed`, so it returns immediately and costs nothing. The run continues exactly at the paused call: no agent is called twice and no cost is charged twice.
- Answers work the same way, through `POST /runs/{id}/answer` from `waiting_for_answer`.
- Replying to a run that isn't waiting, or using the wrong question or approval id, returns **409**.

## Selective reruns

`StageMemo` keys each stage's result by a fingerprint of exactly the inputs that stage reads:

| Stage | Fingerprint inputs |
|---|---|
| evidence | the search request (idea text) |
| deep_search | the same + "deep" |
| scorer *X* | scorer name, rubric set version, idea text, evidence, and the profile **only if** `uses_profile` |

- Changing the profile reruns only the feasibility scorer and the verdict. The evidence and the other three scorers are reused, and each reuse is traced as `reused_unchanged`.
- Changing the idea text reruns everything that depends on it.
- If nothing changed at all, the M2 **verdict cache** returns the stored verdict, and `RunStatus.cache_hit` is true.
- The memo is per process and bounded (5,000 entries).

## Traces

Every step writes a `TraceRecord` (Guide Section 2.3):

| kind | Written for | Notable fields |
|---|---|---|
| `decision` | Orchestrator decisions | `input` = the decision, `output` = details |
| `llm_call` | Agent calls (scorers, skeptic, critic, ideator…) | `model`, tokens, `cost_usd`, `latency_ms`, `retries`, `error` |
| `tool_call` | `search_kb`, `deep_search`, `m11_verdict`, `m11_whatif` | `tool` |

Examples of decisions: `run_created`, `enter_stage:<stage>`, `question_asked`, `approval_requested`, `budget_extended`, `reused_unchanged`, `verdict_cache_hit`, `idea_dropped`, `objection_accepted` / `objection_discarded`, `scorer_abstained`, `debate_converged` / `debate_round_limit`, `run_succeeded` / `run_failed`.

- `step_id` is increasing, and `parent_step` points to the stage decision.
- Traces are logged as JSON lines on stdout (the `trace` log key).
- The run's summary (cost, latency, status) is stored in `traces_index` when the run ends.
- `budget.spent_usd` always equals the sum of the traced `cost_usd`, and a test checks this.

## Live events (`GET /runs/{id}/events`)

The stream uses **Server-Sent Events** (`text/event-stream`). Each message carries:

- `id:` the event's `seq`
- `event:` the `RunEvent.type`
- `data:` the `RunEvent` JSON

The stream replays history, then follows the run until it finishes or pauses for the user. A client resumes with `Last-Event-ID`. The event types are `agent_started`, `agent_finished`, `tool_call`, `cost_update`, `question`, `approval_required`, `result` and `error`. This covers U3 (watch the agents live) and U4 (see the cost).

## Where it runs (Phase 3)

- The orchestrator runs **inside the gateway process**: the gateway builds an `Orchestrator` with the mock `AgentSet`, and runs are asyncio tasks.
- `services/orchestrator/main.py` is still the health-only service app.
- Live run context (events, traces, completed stages) is held in memory. If the process restarts, `GET /runs/{id}` falls back to the stored state, but a paused run cannot be resumed.
- Moving M3 into its own container, behind an HTTP client in the gateway, is part of the platform phase.

## Running the tests

```powershell
pytest tests/orchestrator_tests                 # workflows, runtime, budget, retries, reruns, traces
pytest tests/service_tests/test_runs_api.py     # the same through HTTP, including SSE
pytest                                          # everything (real-service tests skip without PostgreSQL/Redis)
```

Both use real M2 storage on SQLite and the mock agents. No Docker, no model and no network are needed.

## UI status (Phase 3 inspection)

`services/ui/` contains only a README. **There is no frontend yet:**

- no framework installed, no `package.json`
- nothing to run and no URL
- not connected to the gateway

Until it exists, the API is usable through the gateway's interactive docs:

```powershell
uvicorn services.gateway.main:app --port 8001
# http://localhost:8001/docs
```

To try it: register, use the token for the "Authorize" button, then `PUT /profile`, `POST /validate`, `GET /runs/{id}`.

Still missing before a student can use the product:

- the web UI itself (login and profile screens, chat, live progress from SSE, the approval prompt, the verdict card, challenge and what-if, history and compare)
- CORS for the UI origin
- the real M6–M12 modules behind the interfaces above

The UI framework is still an open team decision (ADR 0001 proposes React + Vite + TypeScript).
