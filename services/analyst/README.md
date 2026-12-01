# M7 Niche and Trend Analyst

This module clusters cards into named niches, tracks a monthly time series for each, labels them rising, flat or saturated, and lists gaps. Design: [docs/m7-m8-analyst-ideation.md](../../docs/m7-m8-analyst-ideation.md).

## Interfaces (internal)

- `POST /niches/select`: the niches that fit a profile and an optional wish, with their gaps (Discover)
- `GET /niches?trend=`, `GET /niches/{niche_id}` (series and gaps), `GET /gaps?niche_id=`
- `GET /health`, `GET /ready` (database), `GET /metrics`
- Job: `python -m services.analyst.job` (after M6i ingestion)

## Depends on

- PostgreSQL: cards, `niches`, `niche_stats`, `gaps` (migration 0003)
- Chroma: the stored card embeddings (job only)
- M6 `POST /search` (selection only)

## Must have (Description Section 4)

- [x] Named niches (class-based TF-IDF over k-means clusters)
- [x] Monthly time series (`niche_stats`: launches, mentions)
- [x] Rising, flat and saturated niches
- [x] A list of gaps that feeds M8 and M9, every gap citing evidence ids
