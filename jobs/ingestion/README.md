# M6i Ingestion jobs

These jobs turn the cards the scouts fetched (M4, through M5) into the knowledge base. The steps are validate, de-duplicate, chunk, embed and index. The code is in `services/kb/ingest.py`. Design: [docs/m6-knowledge-base.md](../../docs/m6-knowledge-base.md).

## Reproducing the dataset

1. **Collect.** Run the versioned query list [`queries.txt`](queries.txt) through the scouts. It only reaches official APIs, through M5. Product Hunt needs `PRODUCTHUNT_TOKEN` in the environment.

   ```powershell
   $env:SCOUT_SNAPSHOT_PATH = "data/snapshots/kb-collection.jsonl"
   python -m services.scouts.collect --queries jobs/ingestion/queries.txt --limit 50 --sources hackernews,github,producthunt
   ```

2. **Ingest.** This step is repeatable: running it again adds nothing.

   ```powershell
   python -m services.kb.ingest --snapshot data/snapshots/kb-collection.jsonl
   ```

The raw collection (`data/snapshots/`) is not committed because it is large and live data changes. What is committed is the query list and the scripts. For CI there is also a small curated snapshot in `eval/retrieval/cards.jsonl`, built by `eval/retrieval/build_snapshot.py`.

## Rules

- **Repeatable without duplicates.** The same source item keeps the same card id. The same product URL from another platform becomes another *sighting* (`card_sources`) of the existing card. An unchanged card is skipped, and a changed card is updated and re-embedded.
- **Card ids everywhere.** Every chunk id is `<card id>#c<n>`, so evidence always traces back to a card in Postgres.
- **Bookkeeping.** Each run writes one `ingestion_runs` row per source with `added`, `updated`, `dropped` and `chunks`. A failed run is recorded as `failed` with its error.
- **Self-repair.** Chunks whose card never reached Postgres (from an interrupted run) are removed at the end of the next run.
- Target: at least 1,500 cards from at least 3 sources.
- Kubernetes (platform phase): a CronJob after the scouts CronJob.
