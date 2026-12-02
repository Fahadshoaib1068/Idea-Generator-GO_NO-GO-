# M9 Validation agents

Four scorers run in parallel (M3): Demand and Pain, Competition and Differentiation, Feasibility for this student (with learning value), and Risk. Design: [docs/m9-m10-validation-finetuning.md](../../docs/m9-m10-validation-finetuning.md).

## Interfaces (internal)

- `POST /scorers/{name}`: one scorer over the retrieved evidence (`ScorerRunRequest` → `ScorerRunResponse`)
- `GET /scorers`: the scorers, their dimensions and rubric versions
- `GET /health`, `GET /ready`, `GET /metrics`

## Depends on

- M6 `POST /search` (the product search for competition and differentiation)
- M10 `POST /score` (model judgment). Without it, the rubric rules score from the features.
- `rubrics/*.yaml` (versioned rubrics)

## Must have (Description Section 4)

- [x] Own rubric, tools and output schema each
- [x] Computed features plus model judgment (the features are in every prompt and every score)
- [x] Every score cites evidence ids, otherwise the scorer abstains
