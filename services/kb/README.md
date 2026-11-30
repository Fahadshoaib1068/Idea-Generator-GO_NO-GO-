# M6 Knowledge Base (RAG)

Searchable memory of idea cards and the source of every piece of evidence.

## Interfaces

- `POST /search`
- `GET /health`, `GET /ready`, `GET /metrics` (shared service kit)

## Depends on

- Postgres (cards)
- Vector store
- Redis (retrieval cache)

## Must have (Description Section 4)

- [ ] Hybrid search with reranking
- [ ] Filters by date, source and niche
- [ ] Card ids for citations
- [ ] Freshness and coverage tracking
- [ ] Retrieval quality measured on at least 20 hand-written queries (eval/retrieval)

## Status

Phase 1: skeleton only. Contracts are in `schemas/` and `docs/api-contracts.md`.
