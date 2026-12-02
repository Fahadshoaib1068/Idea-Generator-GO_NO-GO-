# Verdict tuning (Guide Section 10)

> **Labels.** The 40 ideas were first labelled with AI drafts (Claude). On 2026-12-02 Fahad and Jahanzaib recorded their own verdicts in `human_verdict` for the 38 non-poisoned ideas, and they matched the drafts on all 38. The stored runs were therefore re-scored against the members' labels with the same numbers (`label_source` in the result files).

## Method

1. `scripts/eval_local.py` runs every labelled idea through the real Validate workflow: M6 knowledge base, M9 scorers, M10 (Groq, or the rules when Groq is rate-limited), M11 and M12. It keeps each run's final M11 input.
2. `services/agentops/tune.py` re-runs only the deterministic engine on those inputs. It searches T_go 60–80, T_no 40–60 and floor 1.0–2.5 on a coarse grid. A false GO (system GO, label NO-GO) counts as two errors. On ties it keeps the values closest to the current ones.

On 2026-12-02 Groq's free tier was rate-limited for most calls, so 96% of the scores came from the M9 rubric rules. These results therefore mostly measure the rules, not M10.

## Run 1: starting rules and thresholds (`eval/results/verdict_eval_before.json`)

T_go 70, T_no 50, floor 1.5. **Agreement 0.42 (16/38), 3 false GOs.**

| Label \ System | GO | PIVOT | NO-GO | INSUFF. |
|---|---|---|---|---|
| GO | 10 | 0 | 0 | 0 |
| PIVOT | 11 | 1 | 1 | 0 |
| NO-GO | **3** | 2 | 5 | 0 |
| INSUFFICIENT_EVIDENCE | 2 | 0 | 3 | 0 |

**Tuning could not help.** Run 1 ideas labelled PIVOT scored 70–85, the same range as the GO ones, so no threshold separates them. Looking at the M11 inputs showed three rule faults:

- **Evidence was over-counted.** M6 always returns its top 10 hits, so every idea had "10 sources", demand_pain was 5, and the evidence gate never failed. Thin-evidence ideas were never INSUFFICIENT_EVIDENCE.
- **Scope was ignored.** A self-driving car stack was estimated at 60 hours, so it passed the feasibility gate.
- **Risk terms were missing.** Scraping private profiles and a bot trading students' savings passed the risk gate.

## Fixes (in this PR)

- `services/common/evidence.py`: a hit counts as evidence only if the cross-encoder score is above **-7**.
  - On these ideas, hits that answer the idea mostly score above that, and unrelated ones below it.
  - A first try at -6 was too strict: agreement fell to 0.34 (`verdict_eval_rules_v2.json`, not committed).
  - Products scoring above 1 count as close competitors.
- `services/validators/features.py`:
  - **Whole-product scope:** an operating system, autonomous driving, an MMO, a general social network, a search engine or browser, or a "clone of X" adds hundreds to thousands of hours.
  - **Risk terms:** autonomous driving and public roads, stock trading with other people's savings, private profiles and data taken without consent.
  - **Stated clones:** "same as Notion" names the duplicate product.

## Run 2: fixed rules (`eval/results/verdict_eval_after.json`)

Same thresholds. **Agreement 0.50 (19/38), 0 false GOs.**

| Label \ System | GO | PIVOT | NO-GO | INSUFF. |
|---|---|---|---|---|
| GO | 6 | 0 | 0 | 4 |
| PIVOT | 5 | 2 | 1 | 5 |
| NO-GO | 0 | 0 | 8 | 2 |
| INSUFFICIENT_EVIDENCE | 2 | 0 | 0 | 3 |

## Tuning on run 2 (`eval/results/verdict_tuning.json`)

Best: **floor 2.5** (T_go 70 and T_no 50 unchanged). **Agreement 0.55 (21/38), 0 false GOs.**

| Label \ System | GO | PIVOT | NO-GO | INSUFF. |
|---|---|---|---|---|
| GO | 5 | 1 | 0 | 4 |
| PIVOT | 2 | 5 | 1 | 5 |
| NO-GO | 0 | 0 | 8 | 2 |
| INSUFFICIENT_EVIDENCE | 1 | 1 | 0 | 3 |

**Decision: keep T_go 70, T_no 50 and floor 1.5 in `config/verdict.yaml`.**
- The tuned floor gains 2 ideas out of 38, with no change in false GOs. That is too small a gain to trust on 38 ideas: Guide Section 10 warns against fitting the values tightly to the labelled set.
- A floor of 2.5 would also turn the description's worked example (competition 2.0) from GO into PIVOT.
- The rule fixes (relevance floor, scope, risk terms), which the evaluation found, are the change that helped: false GOs fell from 3 to 0.

## What the remaining disagreements say

- **9 ideas labelled GO or PIVOT, and 2 labelled NO-GO, were INSUFFICIENT_EVIDENCE.** The knowledge base (5,273 cards) has little on study rooms, recipe planners or Readwise-like apps. Deep search could add evidence, but the harness declines it to stay within budget.
- **5 PIVOT ideas were GO.** Crowded markets (habit trackers, uptime monitors, snippet managers) still score high on competition with the rules, because few products in the knowledge base are close word-for-word. M10 or the hosted model judges competition better than the rules.
- **2 thin ideas were GO.** The vague "AI for productivity" (l34) matches many cards. The clarifier should ask a question there; the harness answers with the idea text.

## Reproduce

```powershell
.venv\Scripts\python scripts\dev.py start
.venv\Scripts\python scripts\eval_local.py --labelled eval/verdict/labelled.jsonl --labels human --out eval/results/verdict_eval_after.json
.venv\Scripts\python -m services.agentops.tune --eval eval/results/verdict_eval_after.json
```

Use `--labels human` once the members have labelled.
