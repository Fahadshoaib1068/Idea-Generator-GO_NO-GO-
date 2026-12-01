# Retrieval evaluation (M6)

The CI retrieval quality gate (Guide Section 8.1). It needs no live API and no credentials.

| File | What it is |
|---|---|
| `queries.json` | **26 hand-written queries**. Each lists every card in `cards.jsonl` that answers it |
| `cards.jsonl` | **The committed snapshot** (553 cards: HN, GitHub, Product Hunt). It holds every relevant card, hard distractors on the same topics, and 150 seeded random cards on unrelated topics |
| `build_snapshot.py` | Rebuilds `cards.jsonl` from a live collection (`data/snapshots/kb-collection.jsonl`) |
| `baseline.json` | Metrics the deployed configuration must keep, measured with the real models |
| `test_retrieval_gate.py` | The gate: `pytest eval/retrieval -q` |

**Metrics** (`services/kb/evaluate.py`):

- `recall@5` and `recall@10`: relevant cards in the top k, divided by min(k, number of relevant cards)
- `mrr@10`
- `hit@5`

Four configurations are measured: vector only, keyword only, hybrid (fusion), and hybrid + reranking. Only the last one is deployed and gated. The gate fails if recall@5, recall@10 or MRR@10 drop more than 0.02 below the baseline.

```powershell
pip install -r requirements-kb.txt
python -m services.kb.evaluate        # prints all four, writes eval/results/retrieval.json
pytest eval/retrieval -q              # the gate
```

**Labels need human review.** The queries and their relevant cards were drafted with AI help from the collected cards. Both members should check them (Guide Section 11: the AI-usage log records this). When a label changes, re-run the evaluation and update `baseline.json` in the same PR, saying why.
