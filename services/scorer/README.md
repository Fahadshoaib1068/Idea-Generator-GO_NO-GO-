# M10 Scoring Model

A fine-tuned 1.5B model (QLoRA, Qwen2.5-1.5B-Instruct) that applies the rubrics. It is served by llama.cpp from a Q4_K_M GGUF, with a hosted fallback. Design: [docs/m9-m10-validation-finetuning.md](../../docs/m9-m10-validation-finetuning.md).

## Interfaces (internal)

- `POST /score`: `ScoreRequest` → `ScoreResult` (a `DimensionScore`, plus the path: primary, fallback or abstain). Returns 503 when every model failed.
- `GET /health`, `GET /ready`, `GET /metrics` (`scorer_requests_total{path=…}`, which counts fallbacks)

## Depends on

- The model server at `SCORER_MODEL_URL` (llama.cpp `llama-server`, OpenAI-compatible). The weights are a release asset, **never in git**.
- The hosted fallback: Groq through M5 (`SCORER_FALLBACK_ENABLED`, `GROQ_API_KEY`)

## Must have (Description Section 4, Guide Section 6)

- [x] Validate output against the schema (JSON **and** cited evidence ids). Retry once, then fall back to the hosted model and log it.
- [x] Training data: the builder makes 300+ examples, split by idea (`jobs/finetune/data/`)
- [ ] At least 60 examples checked by hand: needs both members (`handcheck.csv`)
- [ ] Comparison of base, fine-tuned and hosted: the script and notebook are ready, but nothing has been measured yet
