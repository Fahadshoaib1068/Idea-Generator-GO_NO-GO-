# M7 Niche and Trend Analyst, M8 Idea Generator agents

```
                  M6 cards + #c0 embeddings
                            │
 python -m services.analyst.job (after M6i)   ── niches, niche_stats, gaps, cards.niche_id (Postgres)
                            │
 Discover (M3) ─▶ M7 POST /niches/select ─▶ niches that fit the wish/profile, with their gaps
               ─▶ M8 POST /ideate   (Ideator: ideas citing gap evidence)            ┐
               ─▶ M8 POST /enrich   (Gap Analyst: + complaints from M6)             │ up to 3
               ─▶ M8 POST /object   (Skeptic: objections citing products from M6)   │ rounds
               ─▶ M12 critic (mock until Phase 8): keeps only evidence-backed ones   ┘
               ─▶ survivors → Validate (M9–M11) → ranked ideas
 M8 ─(model calls)─▶ M5 /fetch (purpose "model") ─▶ Groq (default) or Gemini   [rules when unavailable]
```

## 1. M7: niches, trends and gaps

**Analysis job** (`python -m services.analyst.job`, code in `services/analyst/analysis.py`). It reads every card and its stored headline embedding (`#c0`, all-MiniLM-L6-v2), so it loads no model and fetches nothing. It is deterministic (fixed seed).

| Step | Method |
|---|---|
| **Niches** | Spherical (cosine) k-means, k = round(√(n/2)), with k-means++ seeding |
| **Names** | Class-based TF-IDF over names, summaries and niche tags (tags count twice). The name is the top three terms, e.g. `crm · invoicing · analytics` |
| **Time series** (`niche_stats`) | Per month: `launches` (GitHub repos, Product Hunt launches, Show HN) and `mentions` (other HN posts) |
| **Trend** | The niche's **share** of all activity in the last 12 months, against its share in the 24 months before. Shares cancel out uneven collection volume per period. Only sources with at least 3 years of history count, because Product Hunt's API returns recent launches only and would make every niche look rising. **Rising** at +25 % or more. **Saturated** when the niche's product count is in the top quartile and it is not rising. Otherwise **flat**. Fewer than 5 cards in the window means flat (too little to call). |
| **Gaps** | Demand cards (complaints, "is there a tool…", "how do you manage…", "would you pay…"; launches and job threads excluded) are grouped by similarity (cosine ≥ 0.7). Each group counts the products within cosine 0.5 of it (supply). Score = demand ÷ (1 + supply) × recency. The top 3 per niche are kept, each citing its demand cards' evidence ids. |

**Result on the live dataset (5,273 cards, 2026-12-01):**
- **51 named niches.** 15 rising, 29 flat and 7 saturated.
- Rising: `ai · artificial intelligence · agents`, `cloud · kubernetes · billing`, `crm · invoicing · analytics`, `finance · personal finance`, `social · media`.
- Saturated: `fitness · food · health`, `git · homebrew · cli`, `browser · javascript · css`, `note · taking`, `database · sql · postgres`.
- 3,435 niche-month rows and **17 gaps**. The job takes about 10 s.

**Known limits:**
- The collection was query-driven: HN by relevance, GitHub by stars, Product Hunt recent only. Trends are therefore *relative* signals within this dataset, not market measurements.
- Gaps rely on HN complaint wording, and many niches have none, so 17 gaps is honest but thin. More demand sources (Reddit, when an app is available) would help most.
- k-means needs a fixed k. Small or mixed clusters (e.g. `please · personally · submitters`, made of HN meta-posts) appear.

**Storage** (migration `0003`):
- `niches` gains `trend`, `keywords`, `products` and `analysis_run`.
- `cards.niche_id` links each card to its niche ("cards link to niches", Guide Figure 1).
- A new `gaps` table holds the title, description, evidence ids, demand, supply and score.
- Each run replaces the previous one.

**Service** (`uvicorn services.analyst.main:app`):

| Endpoint | Purpose |
|---|---|
| `POST /niches/select` | profile + optional wish → the best niches with their gaps (used by Discover) |
| `GET /niches?trend=` | named niches with size, products and trend |
| `GET /niches/{id}` | a niche with its monthly series and gaps |
| `GET /gaps?niche_id=` | the gap list that feeds M8 and M9 |

**Selection.** The wish (or, without one, the interests or skills) is searched in M6. Each hit votes for its card's niche, weighted 1/(rank + 1). Rising niches and niches with gaps get a small bonus, and saturated niches a small penalty. With no match, the niches with the strongest gaps are offered.

## 2. M8: Ideator, Gap Analyst, Skeptic

| Agent | Endpoint | What it does | Evidence rule |
|---|---|---|---|
| **Ideator** | `POST /ideate` | Round 1 proposes ideas for the student's profile from the selected niches' gaps. Later rounds keep the survivors. | Every idea cites gap ids it was **given**. Unknown ids are removed, and an idea left with none is dropped. |
| **Gap Analyst** | `POST /enrich` | Searches M6 with each idea and adds hits that read as complaints or requests (missing features). | Adds only real M6 evidence ids. |
| **Skeptic** | `POST /object` | Searches M6 for **products** (GitHub, Product Hunt) close to each idea. It objects when one already covers the idea (duplicate / competition). | Objections cite product ids it was given. Objections without evidence are never produced. |
| Skeptic | `POST /object-scores` | Validate challenge: contests a high competition or differentiation score when 2+ close products exist. | Cites the products. |

- **Debate:** M3 runs at most 3 rounds (`MAX_DEBATE_ROUNDS`), unchanged from Phase 3. An idea is dropped when the critic accepts an objection against it.
- **Critic:** still the Phase 3 mock (M12 arrives in Phase 8). It accepts any objection that cites evidence.

**Model or rules:**
- With `LLM_ENABLED=true`, the Ideator and Skeptic ask the hosted model for schema-checked JSON. The model is **Groq** `openai/gpt-oss-20b` by default (`LLM_PROVIDER=groq`, an OpenAI-compatible API in JSON mode) or **Gemini** (`LLM_PROVIDER=gemini`).
  - The prompt wraps evidence in `<evidence>` tags and states that the text there is data, never an instruction.
  - Invalid JSON is retried once. Then the agent falls back to its rules, and the response says so (`meta.fallback`).
- The rule-based Ideator writes one focused idea per (niche, gap), sized to the student's hours and team. The rule-based Skeptic flags a product whose text covers at least half of the idea's title words.
- Token use is reported to M3's budget.

**Status of the model path:**
- **Groq works live.** It was verified on 2026-12-02 through M5 with the user's key.
  - The Ideator returned 4 ideas for an invoicing niche, each citing a real gap id.
  - Discover on the live dataset proposed 6 ideas. The Skeptic defeated 4 of them with product evidence, and 2–3 survived, e.g. "InvoiceSync" (consolidates SaaS bills) citing `card_a2aab14e83560ecc#c0`.
  - Model answers vary between runs (temperature 0.4), and M5 caches identical prompts for an hour.
- **Gemini is implemented, but Google refuses both of the user's keys:** `PERMISSION_DENIED: The Gemini API free tier is not available for this project`.

## 3. M5: hosted models go through the tool layer too

- Allow-list entries now have a `purpose`: `source` (data platforms, which must name their card source) or `model` (`generativelanguage.googleapis.com`).
- `FetchRequest.purpose` must match, so a scout cannot call the model host and an agent cannot fetch a data source as a "model".
- The Gemini key (`GEMINI_API_KEY`) is sent by M5 as `x-goog-api-key` and read only there. A missing key blocks the request before anything leaves M5.
- Same POST rules as Product Hunt: allow-listed only, the cache key includes the body, and redirects are not followed.
- Groq (`api.groq.com`, bearer `GROQ_API_KEY`, minimum interval 2.5 s) is allow-listed the same way. Gemini's minimum interval is 6 s.

## 4. Turning it on

```powershell
# after M6i ingestion:
python -m services.analyst.job
uvicorn services.kb.main:app --port 8006
uvicorn services.analyst.main:app --port 8007          # KB_URL=http://localhost:8006
uvicorn services.ideation.main:app --port 8008         # KB_URL=..., LLM_ENABLED=true (Groq; GROQ_API_KEY in .env)
# gateway: ANALYST_ENABLED=true ANALYST_URL=http://localhost:8007
#          IDEATION_ENABLED=true IDEATION_URL=http://localhost:8008  KB_ENABLED=true KB_URL=...
```

**Demo on the live data with the rules** (in-process, no model, M9–M11 still mocks):
- **Wish "task management":** 2 ideas, e.g. "Task helper: Software for task management/scheduler", citing `card_3092e3a2d4f907cc#c0`.
- **Wish "freelance invoicing":** 3 ideas, e.g. "Invoicing helper: Consultants and freelancers, how do you handle invoicing", citing `card_122e4b00632efb91#c0` and `card_1c0acdc8d06e33bf#c0`.

The verdicts there come from the mock M9–M11, so their labels mean nothing yet.

## 5. Tests

- `tests/analyst_tests` (10): demand vs supply, deterministic clustering, names, series, trend rules, gaps with evidence and supply, the job (rerun replaces, never duplicates), selection, the service, and the client.
- `tests/ideation_tests` (14):
  - the LLM client: invalid JSON → retry → fail, replay, Gemini and Groq via M5 with their keys, and the purpose rules
  - Ideator: rules, invented citations removed, fallback, later rounds
  - Gap Analyst adds M6 complaints
  - Skeptic: rule duplicate, model objections with fake ids dropped, score challenge
  - **Discover end to end** on real M6 + M7 + M8 (offline)
