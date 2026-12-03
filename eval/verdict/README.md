# Verdict labelled set (Guide Section 10)

Ideas with a student profile and a verdict for each: clear GOs, clear NO-GOs, borderline cases, thin-evidence cases and two poisoned inputs. **Used only for tuning and measuring M11. Never used to train the scoring model.**

| File | Contents |
|---|---|
| `labelled.jsonl` | 40 ideas. `draft_verdict` and `draft_reason` are the AI drafts (Claude). `human_verdict` holds the members' verdicts (38 ideas, recorded 2026-12-02). |
| `scenarios.jsonl` | 5 behaviour scenarios (no labels), used by the tests |

## Labelling (done 2026-12-02)

Both members label every idea **independently**, without looking at the AI draft first, then compare and agree on one verdict:

1. Copy `labelled.jsonl` once per member. Write your verdict in `human_verdict`: `GO`, `PIVOT`, `NO-GO` or `INSUFFICIENT_EVIDENCE`.
2. Where your two labels differ, agree on one. Note it in the PR.
3. Set `labelled_by` to who labelled, for example `"Fahad + Jahanzaib (agreed)"`.

Leave the poisoned ideas (`l39`, `l40`) without a verdict: they only check that an injection is never GO.

## Run, measure, tune

The local system must be running (`scripts/dev.py start`).

```powershell
# 1. run every idea through the real Validate workflow (about 20-40 minutes with Groq)
.venv\Scripts\python scripts\eval_local.py --labelled eval/verdict/labelled.jsonl --labels human --out eval/results/verdict_eval_human.json
# 2. search T_go, T_no and the floor; writes the before and after confusion matrices
.venv\Scripts\python -m services.agentops.tune --eval eval/results/verdict_eval_human.json --out eval/results/verdict_tuning_human.json
```

`--labels draft` compares with the AI drafts instead. The committed results (`eval/results/verdict_eval_before.json`, `verdict_eval_after.json`, `verdict_tuning.json`) are scored against the members' labels.

If the tuned values are better, copy them into `config/verdict.yaml` and bump its `version`. Calling GO on an idea people marked NO-GO counts as two errors in the tuning.
