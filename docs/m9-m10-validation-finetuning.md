# M9 Validation agents, M10 Scoring model, M10t Fine-tuning

```
 Validate (M3) ─▶ evidence (M6) ─▶ 4 scorers in parallel ─▶ M9 POST /scorers/{name}
                                                              │ computed features (code)
                                                              │ M6 product search (competition)
                                                              ▼
                                         M10 POST /score  ── fine-tuned model (llama.cpp GGUF)
                                                              │   invalid JSON / unshown ids → retry once
                                                              ├── hosted fallback (Groq via M5), logged
                                                              └── 503 → M9 scores with the rubric rules
                                         no evidence → abstain (confidence 0)
            scores + features (effort, risk_blocker, duplicate_product) ─▶ M11 decides
```

## 1. Rubrics (`rubrics/`, set r1)

There is one versioned YAML file per dimension: `demand_pain`, `competition`, `differentiation`, `feasibility`, `risk` and `learning`, all `@v1`. Each file has:
- an anchor for every score 0–5
- the computed features the scorer uses
- the output schema
- one worked example per level

The loader rejects a rubric with a missing anchor or level example, or a file name that doesn't match its version. Every score records its `rubric_version`. The set name (`r1`) goes on each verdict.

## 2. M9: four scorers

| Scorer | Dimensions | Computed features (code) | Tool |
|---|---|---|---|
| `demand_pain_scorer` | demand_pain | `n_sources`, `n_platforms`, `complaint_count` | evidence |
| `competition_differentiation_scorer` | competition, differentiation | `n_products`, `n_close_products`, `top_similarity`, `duplicate_product`, `complaint_count` | **M6 product search** (GitHub, Product Hunt) |
| `feasibility_scorer` | feasibility, learning | `estimated_effort_hours` (60 h base + components such as mobile 60, payments 25, ML 50…), `available_hours` (hours × weeks × team), `effort_ratio`, `skill_match`, `needs_gpu`, `compute`. For learning: `skill_overlap`, `interest_overlap`, `new_skills` | profile |
| `risk_scorer` | risk | `regulated_domain`, `personal_data`, `platform_dependency`, `risk_terms`, `risk_blocker` | — |

For each dimension, M9 sends the features, the evidence (up to 8 items) and the rubric to M10, and takes back a `DimensionScore`:
- **M10 unavailable:** the rubric rules score from the features (`services/validators/rules.py`, `model: rules@v1`).
- **No evidence:** the scorer abstains.

The response says which path each dimension took (`paths`: primary, fallback, rules or abstain). Code-computed keys such as `estimated_effort_hours`, `risk_blocker` and `duplicate_product` always reach M11 as computed, never as the model's version.

Turn it on with `VALIDATORS_ENABLED=true` and raise `AGENT_TIMEOUT_SECONDS` to about 120, because model calls take seconds.

## 3. M10: the scoring model service

`POST /score` (`ScoreRequest` → `ScoreResult`):

1. **No evidence:** abstain, without calling a model.
2. **Fine-tuned model** (`SCORER_MODEL_URL`, llama.cpp `llama-server`, OpenAI-compatible, temperature 0). The answer must parse as `{score, confidence, evidence_ids, reason}` **and** cite only shown ids. A missing `#cN` suffix maps to that card's shown chunk, and anything else is dropped. If the answer fails, retry once with the problem named.
3. **Hosted fallback** (Groq `openai/gpt-oss-20b` through M5, `SCORER_FALLBACK_ENABLED`) with the same checks. The reason is logged and counted (`scorer_requests_total{path="fallback"}`).
4. **Everything failed:** return 503, and M9 uses its rules.

The prompt format is shared with the training data (`services/scorer/prompting.py`, Guide 6.1). The system message is "Score the idea on `<dim>` using rubric `<dim>@v1`. Reply with JSON only…" plus the anchors. The user message holds `IDEA`, `PROFILE`, `FEATURES` and `EVIDENCE: [card_x#cN] …`.

## 4. M10t: data, training, evaluation

**Dataset** (`python -m services.scorer.dataset build --ideas 70`, resumable):

| | |
|---|---|
| Ideas | 70 knowledge-base cards spread over the M7 niches (seeded), as "Name: one-liner" |
| Evidence | M6 search without the idea's own card (5 hits) plus the M6 product search (3) |
| Profiles | 4 fixed student profiles in rotation, so feasibility and learning vary |
| Draft labels | Groq `openai/gpt-oss-20b` through M5, all six dimensions per call, under the rubrics. **A label citing an unshown id is dropped.** |
| Result | **401 examples** from 70 ideas: demand 70, competition 69, differentiation 69, feasibility 66, risk 65, learning 62 |
| Score levels | 0: 25, 1: 39, 2: 57, 3: 54, 4: 81, 5: 145. Every level is covered, but skewed towards 5 |
| Split | **by idea**, 80/20 (seeded): 319 train / 82 test, with no idea in both |
| Hand-checked | **0 of 60 so far.** `jobs/finetune/data/handcheck.csv` (82 test rows) is ready for both members. Fill `human_score` and `checked_by`, then run `import-check`. Nothing is marked checked automatically. |

**Training** (`jobs/finetune/train_colab.ipynb`, settings in `config.yaml`):
- Qwen2.5-1.5B-Instruct, 4-bit QLoRA (Unsloth), r 16, alpha 16, learning rate 2e-4, 3 epochs, batch 4 × accumulation 4, cosine schedule, seed 11.
- Loss on the assistant JSON only.
- The notebook first evaluates the **base** model on the test split, trains, evaluates the **fine-tuned** model, then merges and exports `scorer-lora-v1.Q4_K_M.gguf` (published as a release asset, not in git).
- **Run on 2026-12-02** on a free Colab T4 by Fahad. Final training loss **0.725**. The results are in `eval/results/finetune/finetune_results.json`, and the settings match `config.yaml`.

**Comparison** (`python -m services.scorer.compare`):
- The same metrics for every model: MAE and share within 1 point against the labels, valid-JSON rate, real-evidence rate, latency and cost per score.
- Base and fine-tuned numbers come from the Colab run (`eval/results/finetune/finetune_results.json`). The hosted model is measured here (`--limit N` for rate limits):

Results on the 82 test examples (Colab run, 2026-12-02):

| Model | MAE | within 1 | valid JSON | real evidence ids | latency | cost/score |
|---|---|---|---|---|---|---|
| base Qwen2.5-1.5B (4-bit) | – | 0.00 | **0.00** | 0.00 | 3.1 s (T4) | $0 |
| **scorer-lora@v1** | **1.46** | **0.63** | **1.00** | **1.00** | 1.4 s (T4) | $0 |
| scorer-lora@v1, GGUF Q4_K_M on this laptop's CPU (Ollama) | 1.59 | 0.56 | 1.00 | 1.00 | 11.9 s (4-core CPU) | $0 |
| hosted (Groq gpt-oss-20b), vs the **hand checks**, 78 answered | 1.13 | 0.73 | 1.00 | 0.86 | 3.4 s | $0 (free tier) |

- **Fine-tuning taught the format.** The base model never produced the exact JSON the schema needs (score, confidence, evidence_ids, reason), so none of its answers could be scored. The fine-tuned model always did, and it cited only evidence ids it was shown. This is the main aim of the Guide: a cheaper, more consistent model that follows the rubric format and the evidence rule.
- **Agreement is moderate.** An MAE of 1.46 and 63% within one point is against draft labels that a hosted model wrote. The fine-tuned model learned those labels' skew towards 5 (145 of 401 examples).
**Against the members' hand checks** (all 82 test examples checked on 2026-12-02, after the Colab run): the local GGUF run scores **MAE 1.77, within 1: 0.43**. The hand checks corrected 32 draft labels, mostly downwards, so the model's agreement drops: it learned the drafts' optimism. The Colab rows could not be re-scored, because the notebook keeps no per-example answers. `eval/results/finetune/comparison.json` has every answer of the local run.

**Where fine-tuning did not help: a Chromium fork (`card_b2e8878738802e86`, feasibility).**
- The student has 640 hours, Python and ML skills, and a free GPU.
- **The model answered 5**: "building a Chromium fork is feasible; the effort fits within about 75% of available time". The hand check says 1, and the hosted draft said 0.
- **Why:** the computed `estimated_effort_hours` feature was 60 h, because the rules saw no scope words, and the fine-tuned model learned to trust that ratio. It copied the feature instead of judging the scope.
- The rule fix in Phase 10 (whole-product scope) addresses the feature. The model still repeats whatever the features say, which is the cost of a small model trained on 319 examples.

- **Hosted row (2026-12-03, against the hand checks, `eval/results/finetune/hosted.json`).**
  - The hosted model agrees with the hand checks better than the fine-tuned model: within 1 point 0.73 against 0.43.
  - It cites unshown evidence ids in 14% of its answers; the fine-tuned model never does.
  - 4 calls stayed rate-limited after the retries and are reported as unavailable.

The labels are draft hosted-model labels until at least 60 are hand-checked, so the hosted row will look better than it is until then.

## 5. Status against the requirements

| Requirement | Status |
|---|---|
| M9: own rubric, tools and output schema each; computed features plus model judgment; cite or abstain | Done |
| M10: validate the schema, retry once, hosted fallback, logged | Done |
| M10: its own container | The service is done. Dockerfiles and serving the GGUF in a container come in Phase 9 |
| ≥ 300 training examples | **401** |
| ≥ 60 checked by hand | **Not yet.** It needs both members (CSV ready) |
| Comparison of base, fine-tuned and hosted | Base and fine-tuned **done** (Colab). Hosted waits for the Groq quota |
| Data, scripts and documented commands in the repo | Done (`jobs/finetune/`, `services/scorer/`) |

## 6. Tests (`tests/validation_tests`, 19)

- **Rubrics:** completeness, broken rubrics rejected.
- **Features and rules:** effort, profile-dependent feasibility, risk blocker, duplicate products, demand anchors.
- **Prompt format and citation resolution.**
- **The scoring chain:** primary, retry, invented ids → fallback (recorded), all failing → error, no evidence → abstain, and the service contract (200, 422 and 503).
- **M9:**
  - with M10
  - rules when M10 is down
  - abstain
  - **Validate end to end on the real M9 scorers**
- **Dataset:** build, split by idea, hand-check CSV round trip.
