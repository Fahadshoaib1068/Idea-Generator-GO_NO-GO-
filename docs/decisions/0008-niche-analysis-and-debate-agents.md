# 0008: Niche analysis method and evidence-bound debate agents

- **Status:** Proposed (needs approval from both members)
- **Date:** 2026-12-02
- **Builds on:** ADR 0005 (orchestrator and the debate loop), ADR 0006 and ADR 0007 (M5 and M6). It **amends 0006**: M5 also carries hosted-model calls, as a separate `purpose`.

## Context

M7 must name niches, give monthly time series, label rising, flat and saturated niches, and list gaps for M8 and M9. M8's Ideator, Gap Analyst and Skeptic must debate for limited rounds. Every idea must cite gap evidence, and ideas defeated with evidence are dropped.

The team first chose the Gemini free tier as the hosted model. Only M5 may reach the internet. The laptop is small, and CI has no keys.

## Options

- **Niches:**
  1. k-means on the stored embeddings
  2. HDBSCAN or BERTopic
  3. Niche tags only
- **Trend:**
  1. Raw monthly slope
  2. Share of activity, recent vs prior, on long-history sources only
- **Agents:**
  1. Model-only
  2. Rules-only
  3. Model with schema validation and a rule fallback
- **Model access:**
  1. A direct SDK call from M8
  2. Through M5

## Decision

- **Niches:**
  - Seeded spherical k-means on the `#c0` embeddings already in Chroma. There is no new dependency besides numpy and no model load.
  - Class-based TF-IDF names.
  - Tags alone fail because most HN cards have none, and HDBSCAN or BERTopic would add heavy dependencies and leave many cards as noise.
- **Trend:**
  - Share growth over 12 vs 24 months, counting only sources with 3 or more years of history.
  - A raw slope called 42 of 51 niches "rising", because Product Hunt only returns recent launches. With shares, the result was 15 rising, 29 flat and 7 saturated.
- **Gaps:** demand (complaint or request) groups scored by demand ÷ (1 + nearby products), citing their cards.
- **Agents:**
  - Option 3: the model must return Pydantic-validated JSON.
  - Citations are checked against the ids each agent was given.
  - Invalid output is retried once, then the agent falls back to rules and marks the response.
  - Behaviour tests script the model's answers: invalid JSON, invented ids, poisoned evidence wording.
- **Provider:** Groq (OpenAI-compatible, `openai/gpt-oss-20b`) by default, because the Gemini free tier was refused for the user's projects. Gemini stays selectable with `LLM_PROVIDER=gemini`.
- **Model access through M5.**
  - Allow-list entries gain `purpose: model`, and the key is a header that only M5 reads.
  - This keeps the NetworkPolicy rule "only M5 reaches the internet" true for agents too.

## Why

- The analysis is deterministic, explainable and runs in about 10 s over 5,273 cards.
- Evidence checks make citations trustworthy whichever path answered (Guide 12: "scores or claims with no evidence id").
- The fallback keeps Discover working without a key or past a rate limit.
- Live check: with Groq, Discover proposed 6 ideas on the real data, and the Skeptic defeated 4 of them with product evidence.

## Cost

- Rule-based ideas are formulaic. A working model key is needed for richer ideas.
- Trends are relative to a query-driven collection, not market measurements.
- Each M8 debate round makes one M6 search per idea. The Skeptic makes another.

## AI use

Drafted by AI (Claude Code). The method and the numbers are to be checked and changed by both members in PR review.

## Approval

Change the status to **Accepted** once both members have read this record and agree with it.

- [ ] Fahad (`Fahadshoaib1068`), date: ________
- [ ] Jahanzaib (`jahanzeb-niazi`), date: ________
