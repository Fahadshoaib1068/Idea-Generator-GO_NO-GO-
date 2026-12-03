# M6 Knowledge Base (RAG)

The searchable memory of idea cards, and the source of every piece of evidence. Full design: [docs/m6-knowledge-base.md](../../docs/m6-knowledge-base.md).

## Interfaces (internal)

- `POST /search`: hybrid search with reranking. Takes a `SearchRequest` and returns `SearchResponse`, whose hits are `EvidenceItem`s with id `card_x#cN`.
- `GET /cards/{card_id}`: one card and the platforms it was seen on.
- `GET /stats`: freshness, coverage, recent ingestion runs, index version, models.
- `GET /health`, `GET /ready` (database and vector store), `GET /metrics` (includes retrieval cache hits).

## Depends on

- PostgreSQL: `cards`, `card_sources`, `niches`, `niche_stats`, `ingestion_runs` (migration `0002`)
- ChromaDB: the chunks and their embeddings, under the same card ids
- Redis: the retrieval cache. The key includes the index version.
- Models (CPU): `sentence-transformers/all-MiniLM-L6-v2` for embeddings and `cross-encoder/ms-marco-MiniLM-L-6-v2` for reranking (`requirements-kb.txt`)

## Must have (Description Section 4)

- [x] Hybrid search with reranking: vector + BM25, then reciprocal rank fusion, then a cross-encoder
- [x] Filters by date, source and niche
- [x] Card ids for citations: chunk id `card_x#cN` is the evidence id
- [x] Freshness and coverage tracking (`GET /stats`, `ingestion_runs`)
- [x] Retrieval quality measured on at least 20 hand-written queries (`eval/retrieval`, CI gate)

## Run

```powershell
pip install -r requirements-kb.txt
python -m services.kb.ingest --snapshot data/snapshots/kb-collection.jsonl   # M6i
uvicorn services.kb.main:app --port 8006
python -m services.kb.evaluate                                             # retrieval metrics
```
