# M6i Ingestion jobs

These jobs turn pages fetched by the scouts (M4, through M5) into idea cards. The steps are dedupe, chunk, embed and index into M6.

- Repeatable without duplicates: dedupe by canonical URL and content hash.
- Target: at least 1,500 cards from at least 3 sources.
- Every chunk keeps its `card_id`, so evidence ids (`card_x#cN`) always trace back to a card.
- Writes an `ingestion_runs` row (run_id, source, added, dropped) and triggers the drift report (M13).
- Runs as a Kubernetes CronJob.

Status: Phase 1 placeholder.
