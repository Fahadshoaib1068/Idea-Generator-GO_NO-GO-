# 0007: Knowledge base storage, hybrid search with reranking, and Product Hunt

- **Status:** Proposed (needs approval from both members)
- **Date:** 2026-12-01
- **Builds on:** ADR 0002 (schemas), ADR 0004 (M2 storage and cache) and ADR 0006 (scouts and M5). It **amends 0006** on two points: Product Hunt is now a source, and M5 allows POST for one allow-listed host.

## Context

M6 must offer hybrid search with reranking, filters by date, source and niche, card ids for citations, freshness and coverage tracking, and retrieval quality measured on at least 20 hand-written queries. M6i must ingest at least 1,500 cards from at least 3 sources, repeatably and without duplicates.

The third source failed in Phase 4: Reddit refused a new app ("max clients"), and the YC directory's terms forbid scraping. CI must not depend on live APIs or credentials. The development laptop is small.

## Options

- **Vector store:**
  1. ChromaDB
  2. pgvector in the M2 Postgres
  3. FAISS files
- **Keyword half:**
  1. BM25 in M6
  2. Postgres full-text search
- **Reranking:**
  1. A small cross-encoder
  2. None (fusion only)
  3. An LLM reranker
- **Third source:**
  1. Product Hunt's official API (GraphQL POST, token)
  2. Reddit from another account
  3. YC scraping (ruled out by its terms)

## Decision

- **Storage follows Guide Figure 1.**
  - Postgres holds `cards`, `card_sources`, `niches`, `niche_stats` and `ingestion_runs` (migration 0002).
  - **ChromaDB** holds the chunks and embeddings. The team chose Chroma: it is the guide's "vector store" box, kept separate from Postgres.
  - Redis holds the retrieval cache, keyed by the index version.
  - Card ids are shared: chunk id `card_x#cN` is the evidence id.
- **Embeddings:** `all-MiniLM-L6-v2` (384-d, CPU).
- **Keyword:** BM25 in M6, rebuilt from Chroma when the index version changes. It behaves the same on SQLite (CI) and Postgres.
- **Fusion:** reciprocal rank fusion (k = 60), with no score calibration needed.
- **Reranking:** `cross-encoder/ms-marco-MiniLM-L-6-v2` on the top 30 fused chunks only. If the model cannot load, search falls back to the fused order, and the fallback is visible in `/stats`.
- **Third source: Product Hunt.**
  - `FetchRequest` gains `method` and `json_body`.
  - M5 refuses POST unless the host sets `allow_post` (only `api.producthunt.com`).
  - The cache key includes the body, redirected POSTs are not followed, and a missing required token blocks the request inside M5.
- **CI:** a curated snapshot (553 cards) and 26 queries are committed, and the job `retrieval-gate` checks recall@5, recall@10 and MRR@10 against `baseline.json` (tolerance 0.02). The two public models are cached between runs.

## Why

- On our 26 queries (`eval/retrieval`), recall@5 rose from **0.82** (vector only) and **0.80** (keyword only) to **0.87** with hybrid fusion. With reranking it reached **0.88**, and recall@10 reached **0.91** (vector only: 0.89).
- The two halves fail on different queries, which is the case fusion is for.
- BM25 finds exact product names that the 384-d embedding blurs.
- The cross-encoder fixes the order among candidates that both halves agree are close.
- Product Hunt adds launched products with topics, which is exactly the "competition" and "duplicate" evidence the verdict gates need. It also uses an official API, as the guide asks.

## Cost

- A heavier KB image: torch CPU, sentence-transformers and chromadb (about 1 GB installed).
- Two model downloads (about 180 MB), cached.
- Reranking adds roughly tens of milliseconds per query for 30 pairs on CPU.
- One more stateful service (Chroma) in Kubernetes.

## AI use

Drafted by AI (Claude Code). The options, numbers and query labels are to be checked and changed by both members during PR review.

## Approval

Change the status to **Accepted** once both members have read this record and agree with it.

- [ ] Fahad (`Fahadshoaib1068`), date: ________
- [ ] Jahanzaib (`jahanzeb-niazi`), date: ________
