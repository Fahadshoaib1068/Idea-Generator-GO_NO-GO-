# M8 Idea Generator agents

The Ideator, Gap Analyst and Skeptic debate to propose ideas that fit the profile. Design: [docs/m7-m8-analyst-ideation.md](../../docs/m7-m8-analyst-ideation.md).

## Interfaces (internal)

- `POST /ideate` (Ideator), `POST /enrich` (Gap Analyst), `POST /object` and `POST /object-scores` (Skeptic)
- `GET /health`, `GET /ready`, `GET /metrics`

## Depends on

- M6 `POST /search` (complaints and products as evidence)
- M7 (its niches and gaps arrive in the Ideator's request)
- M5 for model calls (Groq by default or Gemini, `LLM_ENABLED=true`). Without a model, the agents use their rules.
- M12 critic (the M3 mock until Phase 8)

## Must have (Description Section 4)

- [x] Limited debate rounds (M3: at most 3)
- [x] Every idea cites its gap evidence. Ids the agent was not given are removed, and an uncited idea is dropped.
- [x] Ideas defeated with evidence are dropped. Skeptic objections cite products, and the critic keeps only supported ones.
