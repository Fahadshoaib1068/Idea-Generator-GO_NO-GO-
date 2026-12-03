# M6 Knowledge Base and M6i Ingestion

```
 M4 scouts ──(M5 only)──▶ snapshot (JSON lines) ──▶ M6i ingest ─┬─▶ Postgres: cards, card_sources,
 python -m services.scouts.collect                              │   niches, niche_stats, ingestion_runs
                                                                └─▶ Chroma: chunks card_x#cN + embeddings
 M3 orchestrator ──POST /search──▶ M6 ─▶ filters ─▶ vector (Chroma) ─┐
                                        ─▶ keyword (BM25) ───────────┼─▶ RRF ─▶ cross-encoder ─▶ 1 hit/card
                                  Redis retrieval cache (key includes the index version) ◀─┘
```

## 1. Storage (Guide Figure 1)

| Store | Holds | Why |
|---|---|---|
| **PostgreSQL** (shared M2 database, migration `0002`) | `cards` (the guide's id, name, one-liner, problem, customer, niche tags, plus stage, source, URL, dates, text, canonical URL, content hash), `card_sources` (every platform and URL a card was seen on), `niches`, `niche_stats` (filled by M7), `ingestion_runs` | Relational facts, de-duplication keys, run bookkeeping |
| **ChromaDB** | One record per chunk: id `card_x#cN`, text, 384-d embedding, metadata (card id, source, published and fetched dates as `YYYYMMDD`, niche tags) | The guide's "vector store". Chroma is our choice (the user decided this), not pgvector |
| **Redis** | Retrieval cache: `v1:retrieval:<index version>:<request hash>` | Repeat searches are free. A new ingestion changes the index version, so stale results are never served |

**Card ids stay consistent across stores.** A card id is `card_<sha256(source:native id)[:16]>` (from M4). Chunk ids are `<card id>#c<n>`, and they are the evidence ids every score and claim cites (Guide 2.2). `#c0` is always the card's headline (name and one-liner), the same id M4's deep search already cites. Search never returns a chunk whose card is not in Postgres.

## 2. Ingestion (M6i)

`python -m services.kb.ingest --snapshot <file>` (code: `services/kb/ingest.py`):

1. **Validate.** Each line must parse as an `IdeaCard`. Invalid lines are counted, not fatal.
2. **De-duplicate.**
   - Same card id, same content hash: skipped (`dropped`).
   - Same card id, changed content: updated, and its old chunks are deleted and re-embedded (`updated`).
   - Same **canonical URL** from another platform (host without `www`, no tracking parameters, no fragment or trailing slash): a new `card_sources` sighting of the existing card (`updated`). The same product on HN and Product Hunt is one card seen on two platforms, which is what the Evidence gate counts.
   - Duplicates inside one batch: `dropped`.
3. **Chunk.** `#c0` is the headline. Then 600-character windows with a 100-character overlap over text, problem and customer, cut at sentence or word boundaries. Each chunk is prefixed with the product name so keyword search finds it by name.
4. **Embed.** `all-MiniLM-L6-v2`, CPU, normalised, in batches of 128.
5. **Index.** Chroma upsert by chunk id, then a Postgres commit. If Postgres fails after Chroma, re-running overwrites the same chunk ids. Any orphan chunks are removed at the end of every run.
6. **Record.** One `ingestion_runs` row per source with `added`, `updated`, `dropped`, `chunks` and status.

## 3. Hybrid search with reranking (M6 `POST /search`)

1. **Filters** (`SearchFilters`): sources, published date range, niche tags. They are applied to both halves. Cards without a published date are excluded when a date filter is set.
2. **Vector search:** the query embedding against Chroma (cosine), 50 candidates.
3. **Keyword search:** Okapi BM25 (k1 1.5, b 0.75) over the same chunks, 50 candidates. It is rebuilt from Chroma whenever the index version changes (checked at most every 30 s).
4. **Reciprocal rank fusion:** `Σ 1/(60 + rank)`. No score calibration is needed between cosine and BM25.
5. **Reranking:** `cross-encoder/ms-marco-MiniLM-L-6-v2` reads (query, chunk) pairs for the top 30 fused chunks only. If the model cannot load, search continues in fused order, and `/stats` shows `reranker: fusion-order`.
6. **One hit per card** (its best chunk), then `top_k`.

The hit's `score` is the reranker score. `/stats` reports the models in use.

## 4. Freshness and coverage (`GET /stats`)

- Cards and chunks (Postgres and Chroma counts side by side, so drift between them is visible)
- Per source: cards, newest `fetched_at` and `published_at`
- Freshness: the share of cards fetched in the last 30 days
- Coverage: distinct niche tags, niches with 5 or more cards, top niches
- Sightings per platform, the last 10 ingestion runs, the index version

M13's drift report (a later phase) reads these after each ingestion.

## 5. Sources and dataset

| Source | API | Status |
|---|---|---|
| Hacker News | Algolia HN Search + official Firebase API | Live |
| GitHub | REST repository search | Live |
| **Product Hunt** | Official API v2 (GraphQL, POST, developer token `PRODUCTHUNT_TOKEN`, read only by M5) | **Live** (new in this phase) |
| Reddit | Official Data API | Code kept. Not used: the app registration failed ("max clients") |
| YC directory | No API, and its terms forbid scraping | Not used |

**M5 change for Product Hunt.** `FetchRequest` gains `method` (`get`/`post`) and `json_body`. POST is refused unless the host's allow-list entry sets `allow_post` (only `api.producthunt.com`). The cache key includes the body, a redirected POST is never followed, and a missing required token blocks the request inside M5. Product Hunt URLs are stored without the API's tracking parameters.

**The dataset (2026-12-01).** The scouts ran over the 50 queries in `jobs/ingestion/queries.txt` (official APIs only, through M5), and M6i ingested the result with the real models on CPU:

| Source | Raw cards | After de-duplication | Chunks |
|---|---|---|---|
| Hacker News | 2,465 | 2,398 | 3,132 |
| GitHub | 2,245 | 2,227 | 4,653 |
| Product Hunt | 648 | 648 | 1,296 |
| **Total** | **5,358** | **5,273** (target: 1,500 from 3 sources) | **9,081** |

- The 85 dropped cards shared a canonical URL with another card in the same batch.
- A second run over the same file added nothing: `added 0, dropped 5,358`. That shows ingestion is repeatable.
- Ingestion took about 8 minutes on the laptop CPU.
- Coverage: 5,952 distinct niche tags, 517 of them with 5 or more cards. The top tags are artificial-intelligence (327), productivity (226), android (158), ai (152) and developer-tools (145).
- The raw collection and the Chroma index are local (`data/`, git-ignored). The committed evaluation snapshot (`eval/retrieval/cards.jsonl`) is a subset of this collection.

## 6. Retrieval quality (`eval/retrieval`)

- **26 hand-written queries** (`queries.json`). Each lists every card in the committed snapshot that answers it.
- **Snapshot** (`cards.jsonl`, 553 cards): every relevant card, plus hard distractors on the same topics and 150 seeded random cards on unrelated topics. It is built from the live collection by `build_snapshot.py`.
- **Metrics:**
  - recall@5 and recall@10, divided by min(k, relevant cards)
  - MRR@10
  - hit@5

**Results.** Measured on the 553-card snapshot (547 cards after de-duplication) and 26 queries with `all-MiniLM-L6-v2` and `ms-marco-MiniLM-L-6-v2`. The numbers are in `baseline.json`.

| Configuration | recall@5 | recall@10 | MRR@10 | hit@5 |
|---|---|---|---|---|
| Vector only | 0.822 | 0.888 | 0.981 | 1.00 |
| Keyword only (BM25) | 0.796 | 0.821 | 0.907 | 1.00 |
| Hybrid (RRF) | 0.868 | 0.877 | 1.000 | 1.00 |
| **Hybrid + rerank (deployed)** | **0.880** | **0.906** | 0.981 | 1.00 |

- Hybrid search lifts recall@5 by 0.05 over vector-only search.
- Reranking lifts recall@10 by a further 0.03, at the cost of one first-rank swap in MRR.
- Vector search alone missed half the relevant cards on "privacy-focused email client" and "shared inbox for customer support teams". Keyword search alone missed "GUI to manage Kubernetes clusters" and an ATS-resume query. The hybrid configuration has no query below 0.6 recall@5.

**The CI gate** (`pytest eval/retrieval -q`, job `retrieval-gate`) builds the knowledge base from the snapshot with the real models and fails if hybrid + rerank falls more than 0.02 below `baseline.json` on recall@5, recall@10 or MRR@10. It needs no live API or credentials. The two public models are downloaded once and cached.

## 7. Orchestrator integration

`KB_ENABLED=true` (with `KB_URL`) makes the Validate **Evidence** stage call M6 (`KbEvidenceRetriever`). Deep search stays with the M4 scouts (`SCOUTS_ENABLED`) or the mock. The default is off, so tests and laptop runs keep the Phase 3 mock. A 5xx or timeout from M6 is a retryable agent error, and a 4xx is permanent.

## 8. Running locally

```powershell
pip install -r requirements-kb.txt                       # torch CPU, sentence-transformers, chromadb
python -m services.kb.ingest --snapshot data/snapshots/kb-collection.jsonl
uvicorn services.kb.main:app --port 8006                  # CHROMA_PATH=data/chroma by default
python -m services.kb.evaluate                            # writes eval/results/retrieval.json
pytest tests/kb_tests                                     # offline: hashing embedder, in-memory store
pytest eval/retrieval -q                                  # the CI gate (real models)
```

## 9. What remains for Kubernetes (platform phase)

- Chroma as a StatefulSet with a PVC (`CHROMA_HOST`), and M6 as a Deployment with readiness on the database and vector store.
- An M6i CronJob after the scouts CronJob, reading the snapshot from a shared PVC.
- The models baked into the KB image, or pulled from a cache volume, so pods start offline.
- Requests and limits from measurement (`kubectl top`). The embedder and cross-encoder need roughly 0.5 to 1 GB.
