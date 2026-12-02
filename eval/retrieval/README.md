# Retrieval Evaluation (M6)

The CI retrieval quality gate (Guide Section 8.1). It requires no live API or credentials.

| File | What it is |
|---|---|
| `queries.json` | **26 hand-written queries.** Each lists every card in `cards.jsonl` that answers it. |
| `cards.jsonl` | **The committed snapshot** (553 cards: HN, GitHub, Product Hunt). It holds relevant cards, hard distractors on the same topics, and 150 seeded random cards on unrelated topics. |
| `build_snapshot.py` | Rebuilds `cards.jsonl` from a live collection (`data/snapshots/kb-collection.jsonl`). |
| `baseline.json` | Metrics the deployed configuration must maintain, measured with the real models. |
| `test_retrieval_gate.py` | The gate: `pytest eval/retrieval -q`. |

## Metrics

The metrics are implemented in `services/kb/evaluate.py`:

- `recall@5` and `recall@10`: relevant cards retrieved in the top k, divided by the minimum of k and the number of relevant cards.
- `mrr@10`
- `hit@5`

Four configurations are measured:

1. Vector only
2. Keyword only
3. Hybrid (fusion)
4. Hybrid + reranking

Only the hybrid + reranking configuration is deployed and gated.

The gate fails if `recall@5`, `recall@10`, or `MRR@10` drops more than 0.02 below the baseline.

## Running the evaluation

```powershell
pip install -r requirements-kb.txt
python -m services.kb.evaluate
pytest eval/retrieval -q
```

The evaluation prints results for all four configurations and writes `eval/results/retrieval.json`.

## Human Review of Labels

The queries and their relevant-card labels were reviewed by both project members, Fahad and Jahanzaib.

<badge color="success">Approved</badge> **Human review completed by both team members.**

Both members checked and approved the queries and their relevant-card labels in accordance with Guide Section 11. The review is complete.

If a label is changed in the future, rerun the evaluation and update `baseline.json` in the same PR, documenting the reason for the change.