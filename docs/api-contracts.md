# API contracts

All bodies are JSON and are defined once in [`schemas/`](../schemas). The model names below are the Python classes.

- **Versioning:** public endpoints are under `/api/v1`. A breaking change gets `/api/v2`, and v1 is kept until clients move. `/health`, `/ready` and `/metrics` are unversioned on every service.
- **Errors:** every service returns `ErrorResponse`:
  `{"error": {"code": "validation_error", "message": "...", "details": ..., "request_id": "..."}}`.
  Codes: `bad_request`, `unauthorized`, `forbidden`, `not_found`, `conflict`, `validation_error` (422), `rate_limited` (429), `not_implemented` (501), `unavailable` (503), `internal_error` (500).
- **Request id:** clients may send `X-Request-ID`. Otherwise one is generated. It is echoed in the response header, the error body and every log line.
- **Auth:** public endpoints except `/auth/*` and `/health` need `Authorization: Bearer <token>`. The user id always comes from the token, never from the body.
- **Live OpenAPI:** run the gateway and open `/docs`. Every endpoint below is there with its schema.

Status legend:

- **Done (Phase N)** means implemented and tested.
- **501** means the route exists with its full schema and returns `not_implemented` until its phase.
- **Planned** means the route is not in code yet; the schema exists.

Auth, sessions, the database and the cache are described in [m2-storage.md](m2-storage.md).

## Shared

| Endpoint | Response | Status |
|---|---|---|
| `GET /health` | `HealthResponse` (process alive) | Done, all services |
| `GET /ready` | `HealthResponse`. 503 when a readiness check fails | Done, all services |
| `GET /metrics` | Prometheus text (`http_requests_total`, latency) | Done (basic), all services |

## Public API (M1 Gateway)

| Endpoint | Request | Response | Status |
|---|---|---|---|
| `POST /auth/register` | `RegisterRequest {email, password(≥8)}` | 201 `TokenResponse`. 409 duplicate email (case-insensitive), 422 invalid | **Done (Phase 2)** |
| `POST /auth/login` | `LoginRequest {email, password}` | `TokenResponse {access_token, token_type, expires_in, user_id}`. 401 `Invalid email or password` | **Done (Phase 2)** |
| `GET /profile` | — | `StudentProfile` (own profile only). 404 if not created yet | **Done (Phase 2)**, auth |
| `PUT /profile` | `ProfileUpdate` (profile without `user_id`; a `user_id` in the body is 422) | `StudentProfile`. Creates or replaces, bumps the profile version, invalidates the user's cached verdicts | **Done (Phase 2)**, auth |
| `POST /discover` | `DiscoverRequest {niche?, max_ideas}` | 202 `RunCreated {run_id, kind, state}`. 409 if the caller has no profile | **Done (Phase 3)**, auth. Agents are mocks (see m3-orchestrator.md) |
| `POST /validate` | `ValidateRequest {title, text, idea_id?}` | 202 `RunCreated`. 404 if `idea_id` is not the caller's, 409 without a profile | **Done (Phase 3)**, auth |
| `GET /runs/{id}` | — | `RunStatus {state, cost_usd, pending_question?, pending_approval?, verdict?, ideas[], cache_hit}`. 404 for other users' runs | **Done (Phase 2)**, auth: state and cost. Results are filled in by M3 |
| `GET /runs/{id}/events` | — | SSE (`text/event-stream`): `id: seq`, `event: type`, `data: RunEvent JSON`. Replays after `Last-Event-ID`, then streams until the run finishes or pauses | **Done (Phase 3)**, auth |
| `POST /runs/{id}/answer` | `AnswerRequest {question_id, answer}` | `RunStatus` (resumes the run). 409 if not waiting or wrong question | **Done (Phase 3)**, auth |
| `POST /runs/{id}/approve` | `ApproveRequest {approval_id, decision: approve\|decline}` | `RunStatus` (resumes, or skips/cancels on decline). 409 if not waiting or wrong id | **Done (Phase 3)**, auth |
| `POST /ideas/{id}/challenge` | `ChallengeRequest {version, dimension, claim, evidence_ids[]}` | `ChallengeResponse {outcome: defended\|removed, explanation, updated_score?, verdict}` | **Done (Phase 9)**. M12 claim check. When the claim is removed, the score drops and M11 decides again |
| `POST /ideas/{id}/whatif` | `WhatIfRequest {version, change}` | 202 `RunCreated` (new version) | **Done (Phase 9)**. Creates version N+1 and re-validates |
| `GET /cards/{id}` | none | `{card_id, name, summary, source, url, platforms}` | **Done (Phase 9)**. Evidence links for the UI, read from M6 |
| `GET /ideas` | — | `IdeaSummary[]` (caller's ideas, newest first) | **Done (Phase 2)**, auth |
| `GET /ideas/{id}/versions` | — | `IdeaVersion[]` with each version's latest verdict. 404 for other users' ideas | **Done (Phase 2)**, auth |
| `GET /compare?a={id}&b={id}` | — | `CompareResponse {rows: CompareRow[6], verdict_a, verdict_b}` from each idea's latest verdict. 404 if either idea is not the caller's | **Done (Phase 2)**, auth |
| `GET /metrics` | — | Prometheus text, plus `cache_lookups_total` | Done |

Every endpoint is implemented. Challenge and what-if need auth, check ownership, and pass their free text through the M12 input rail. POST, PUT and DELETE are rate-limited per client (429 with `Retry-After`). The orchestrator itself is described in [m3-orchestrator.md](m3-orchestrator.md).

`RunEvent.type` values: `agent_started`, `agent_finished`, `tool_call`, `cost_update`, `question`, `approval_required`, `result`, `error`.

## Internal APIs (cluster-only, not exposed by the Ingress)

| Module | Endpoint | Request | Response | Status |
|---|---|---|---|---|
| M5 Tool Layer | `POST /fetch` | `FetchRequest {url, source?, purpose (source/model), method (get/post), json_body?, run_id?, use_cache}` | `FetchResponse {status_code, text (sanitised), from_cache, blocked_reason?, error?, injections_removed, fetched_at}`. Always 200; `blocked_reason` = refused by policy (`domain_not_allowed`, `unsafe_url`, `robots_disallowed`, `rate_limited`, …), `error` = allowed but failed | **Done (Phase 4)**. POST only for hosts with `allow_post` (Product Hunt GraphQL, Phase 5). See m4-m5-scouts-tools.md |
| M7 Niche Analyst | `POST /niches/select`, `GET /niches`, `GET /niches/{id}`, `GET /gaps` | `NicheSelectRequest {profile, niche?, limit}` | `NicheSelectResponse {choices: [{niche: NicheSummary, gaps: [GapItem], match}]}`, `NicheDetail {…, series, gaps}` | **Done (Phase 6)**. See m7-m8-analyst-ideation.md |
| M8 Idea Generator | `POST /ideate`, `/enrich`, `/object`, `/object-scores` | `IdeateRequest`, `IdeasRequest`, `ScoreObjectionRequest` | `IdeasResponse {ideas, meta}`, `ObjectionsResponse {objections, meta}`. `meta` says model or rules | **Done (Phase 6)** |
| M9 Validation agents | `POST /scorers/{name}`, `GET /scorers` | `ScorerRunRequest {idea_text, profile, evidence, features}` | `ScorerRunResponse {scores: [DimensionScore], paths, tokens_in, tokens_out}` | **Done (Phase 7)** |
| M6 Knowledge Base | `POST /search` | `SearchRequest {query, filters {sources, niches, published_after/before}, top_k}` | `SearchResponse {hits: [{evidence: EvidenceItem, score}], cache_hit}`. Also `GET /cards/{id}`, `GET /stats` | **Done (Phase 5)**. Hybrid + rerank. See m6-knowledge-base.md |
| M10 Scoring Model | `POST /score` | `ScoreRequest {rubric_version, dimension, idea_text, profile, evidence, features}` | `ScoreResult {score: DimensionScore, path (primary/fallback/abstain), attempts, latency_ms, tokens}`. 503 when every model failed | **Done (Phase 7)**. See m9-m10-validation-finetuning.md |
| M11 Verdict Engine | `POST /verdict` | `VerdictRequest {idea_id, version, run_id, profile, scores[], n_sources, n_platforms, estimated_effort_hours, risk_blocker?, duplicate_product?, weights?, thresholds?}` | `Verdict` | **Done (Phase 8)** |
| M11 Verdict Engine | `POST /whatif` | `EngineWhatIfRequest {base: VerdictRequest, target}` | `Verdict` (with `what_would_make_go`) | **Done (Phase 8)** |
| M12 Critic | `POST /check` | `CheckRequest {claims: [{claim_id, text, evidence_ids}], evidence[]}` | `CheckResponse {results: [{claim_id, supported, reason}], injection_detected}` | **Done (Phase 8)**. Also `POST /rail` (input rail) |
| M13 AgenticOps | `POST /trace` | `TraceRecord[]` (a list) | `TraceAccepted {run_id, step_id, stored}` | **Done (Phase 8)** |
| M13 AgenticOps | `GET /runs/{id}/trace` | — | `TraceRecord[]` (ordered by `step_id`) | **Done (Phase 8)** |

## Core records (Guide Section 2)

| Model | Fields | Validation beyond types |
|---|---|---|
| `StudentProfile` | user_id, skills, hours_per_week, weeks_available, team_size, compute, goal, interests | hours 0–168, weeks 1–52, team 1–10. `compute` ∈ laptop/free_gpu/paid, `goal` ∈ startup/portfolio/course_project. Tags lower-cased and deduped |
| `IdeaCard` | id, name, summary, problem, customer, niche_tags, stage, funding_usd, source, url, published_at, fetched_at, text | `card_…` id, http(s) URL, funding ≥ 0, `published_at ≤ fetched_at` |
| `EvidenceItem` | evidence_id, card_id, quote, source, url, retrieved_at | `card_x#cN` id must belong to `card_id` |
| `DimensionScore` | dimension, score, confidence, evidence_ids, features, reason, rubric_version, model (+ `abstained`) | score 0–5, confidence 0–1. **Evidence ids required unless abstained.** An abstention has confidence 0. The rubric must match the dimension |
| `Verdict` | idea_id, version, run_id, verdict, stability, score, confidence, gates, weights, thresholds, scores, weakest_dimension, what_would_make_go, sensitivity, versions (+ `reasons`) | weights sum to 100, T_no ≤ T_go, flipped > 0 ⇒ BORDERLINE, no GO with a failed gate, PIVOT names the weakest dimension, unique dimensions |
| `TraceRecord` | run_id, step_id, parent_step, agent, kind, tool, input, output, tokens_in, tokens_out, cost_usd, latency_ms, retries, model, cache_hit, error, timestamp | JSON name `ts` (as in the guide). `parent_step < step_id`. A tool_call names its tool, an llm_call names its model |

`RunStatus.cache_hit` (Phase 2) is also an addition: it shows when a verdict came from the M2 cache.

Fields marked `+` are additions to the guide's minimum lists. The guide allows these ("field lists are minimums"), and no guide field was renamed or removed.
