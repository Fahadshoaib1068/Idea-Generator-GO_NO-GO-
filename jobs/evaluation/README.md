# Evaluation harness (M13)

This runs the whole system on the labelled ideas in `eval/verdict` and scores the verdicts (agreement and confusion matrix). It also checks behaviour: tools used, evidence cited, budget kept and injection resisted.

- Runs as a Kubernetes Job, and nightly from Jenkins.
- Results go to `eval/results/*.json` (git-ignored) and are compared with the stored baseline.

Status: Phase 1 placeholder.
