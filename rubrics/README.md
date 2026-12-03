# Rubrics (versioned)

There is one file per dimension, named `<dimension>@v<N>.yaml`, for example `demand_pain@v1.yaml`. Each file has an anchor for every score from 0 to 5 and at least one worked example per level (Guide Section 10).

Dimensions: `demand_pain`, `competition`, `differentiation`, `feasibility`, `risk`, `learning`.

Rules:

- Never edit a published version. Copy it to `@v<N+1>` and run the evaluation again.
- Every `DimensionScore.rubric_version` must name a file here.
- The M13 registry records which versions each verdict used (`Verdict.versions.rubrics`).

Format (from the guide):

```yaml
dimension: demand_pain
version: 1
scale: 0-5      # higher is better for the student
anchors:
  5: "Five or more independent sources on 2+ platforms show the same recurring problem, with growth in the last 6 months."
  3: "Two or three sources show the problem, no clear growth."
  1: "A single weak or old mention."
  0: "No evidence of the problem."
features: [n_sources, n_platforms, complaint_count, trend_growth]
output_schema: score, confidence, evidence_ids, reason
examples:
  - { input: "...", expected: { score: 5, evidence_ids: ["..."] } }
```

**Current set: r1** (all six at `@v1`, written in Phase 7). M9 puts each scorer's computed features into the prompt, and M10 and the fine-tuning data use the same prompt format (`services/scorer/prompting.py`).
