# 0006: Scout sources and the M5 tool layer

- **Status:** Proposed (needs approval from both members). Amended by [ADR 0007](0007-knowledge-base-hybrid-search.md): Product Hunt added, POST allowed for allow-listed hosts; and by [ADR 0008](0008-niche-analysis-and-debate-agents.md): model hosts (purpose `model`)
- **Date:** 2026-11-30
- **Builds on:** ADR 0002 (shared schemas), ADR 0004 (M2 cache) and ADR 0005 (orchestrator interfaces). None of them is changed.

## Context

Scouts must collect startup and product evidence from at least 3 public sources. The guide says: official APIs first, respect robots.txt and rate limits, no private data, never commit keys. Fetched text may contain instructions aimed at models. Only M5 may reach the internet.

## Options

- **Sources:**
  1. HN + GitHub + Reddit, all official APIs
  2. HN + GitHub + Product Hunt (GraphQL, needs a key)
  3. Scraping the YC directory or Product Hunt pages
- **Enforcing "only M5":**
  1. A single `ToolClient` interface, an import rule test, and a NetworkPolicy later
  2. Conventions only
- **Sanitiser:**
  1. Deterministic rules (HTML stripping, hidden characters, instruction patterns)
  2. An LLM classifier

## Decision

- **Sources:**
  - **Hacker News:** the Algolia HN Search API for queries, and the official Firebase API for the newest Show HN stories.
  - **GitHub:** the REST API's repository search.
  - **Reddit:** the official Data API with application-only OAuth.
  - **No scraping.** Product Hunt is left out because a key and GraphQL POST would add a second write-capable method to M5 for no extra coverage.
- **M5 is the only HTTP client in the system**, used through `ToolClient`. Scouts hold no keys. M5 reads them from the environment and adds them as headers.
- **A JSON allow-list config** (`config/tool-layer.json`): exact host match, per-host source binding, rate interval, robots flag and auth type. It is JSON, not YAML, so no new dependency is needed.
- **GET only through `/fetch`.** The one POST (Reddit's token endpoint) is made by M5 itself, to an `internal_only` host.
- **Manual redirect handling.** Every hop is validated again, and DNS answers must be public addresses.
- **A deterministic sanitiser** with visible markers and counts. JSON is sanitised value by value. It is cheap, testable and explainable, and M12 adds a model-based check later.
- **Cards are de-duplicated** by `card_<sha256(source:native_id)>`. Until M6 exists, they go to a JSON-lines snapshot.

## Additive schema changes

`FetchResponse` gains `error` (allowed but failed: network, 5xx, too large) and `injections_removed` (count), plus an `ok` property. No field was renamed or removed. The behaviour of the existing `blocked_reason` is unchanged.

## Why

- Official APIs are the most reliable, cleanly permitted data, as the guide asks.
- One choke point makes the allow-list, robots, rate limits, secrets and sanitising testable in one place, and lets a NetworkPolicy enforce it.
- Deterministic ids make the scheduled job safe to repeat.

## Cost and risks

- Reddit needs a registered app before it returns data. Until then it reports `unavailable`, and the system continues with the other two sources.
- Rule-based sanitising can miss novel injections or flag unusual benign text. The markers make both visible, and M12 and evidence-backed scoring reduce the impact.
- Rate limiting is per process. With several M5 replicas it should move to Redis.

## AI use

Drafted by an AI coding assistant (Claude Code). The team must review the source choices and the policies.

## Approval

Change the status to **Accepted** once both members have read this record and agree with it.

- [ ] Fahad (`Fahadshoaib1068`), date: ________
- [ ] Jahanzaib (`jahanzeb-niazi`), date: ________
