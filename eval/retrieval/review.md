# Retrieval queries: review sheet

The 26 queries in `queries.json` were drafted with AI help.

**Status (2026-12-02):**
- AI pre-review done (Claude), with a keep or remove decision for every doubtful card, made from the card's own text in `cards.jsonl`.
- 5 off-topic cards were removed from `queries.json`, and `baseline.json` was re-measured.
- **The two review columns are for Fahad and Jahanzaib to tick themselves.**

## Decisions on the doubtful cards

| Query | Card | Card text (short) | Decision |
|---|---|---|---|
| q01 free invoice generator for freelancers | `midday-ai/midday` | invoicing, time tracking and more, "made for freelancers" | keep |
| q01 | `OQELORA` | "track expenses, create invoices and manage your business" | keep |
| q01 | `QuotesForge` | "contractor estimating, invoicing & CRM" | keep |
| q02 track my personal spending and expenses | `Turbobulls v2.0` | "a budget and portfolio tracker" | keep |
| q02 | `OQELORA` | "track expenses" | keep |
| q03 build an ATS-friendly resume | `LimHyungTae/Awesome-PhD-CV` | academic CV templates for PhD applicants, nothing about ATS | **removed** |
| q04 learn vocabulary in a foreign language | "Free audiobooks with synchronized text" | for language learning | keep |
| q05 spaced repetition flashcards app | `Ricotta` | "language learning to replace Anki" | keep |
| q05 | `read-frog` | "AI language learning & flashcards" | keep |
| q07 open source time tracking for freelancers | `ZipBooks`, `Bx` | both include time tracking (not open source, like several other cards here) | keep |
| q08 save and find cooking recipes | `drinks_cocktails_recipes` | a recipes app (drinks) | keep |
| q08 | `react_listify` | "keep track of your favorite food and drink recipes" | keep |
| q11 open-source CRM for small business sales | `ai-crm-agents` | an open-source CRM with a sales pipeline | keep |
| q13 appointment booking for salons and clinics | `TwoBucket` | bookings for mobile car detailing, not salons or clinics | **removed** |
| q14 plan a group trip with friends | `Milo`, `Snowly`, `Calenday` | plan a trip and split costs; ski trips with friends; collaborative trip calendars | keep |
| q17 desktop SQL client for Postgres and MySQL | `Pocket Studio for Supabase` | an Android app for Supabase only, not a desktop client | **removed** |
| q20 GUI to manage Kubernetes clusters | `podman-desktop` | a GUI for containers and Kubernetes | keep |
| q23 privacy-focused email client | `cloudflare/agentic-inbox` | an email client with an AI agent; privacy is not its point | **removed** |
| q23 | `elie222/inbox-zero` | an AI email assistant | **removed** |
| q24 shared inbox for customer support teams | `SparrowDesk Phone Calls` | "phone support in the same inbox as email, chat & WhatsApp" | keep |

## Could not be established

- **q26:** no Flux card exists in `cards.jsonl` (only `influxdata/influxdb`, which is unrelated), so nothing was added.
- **q05:** no other flashcard or spaced-repetition card exists in the snapshot, so nothing was added.

## Effect on the gate

`baseline.json` was re-measured with the real models (hybrid + rerank):

| | recall@5 | recall@10 | MRR@10 |
|---|---|---|---|
| Before | 0.880 | 0.906 | 0.981 |
| After | 0.892 | 0.919 | 0.981 |

## Sign-off

Each member checks the decisions above, then ticks their own box.

| | Fahad | Jahanzaib |
|---|---|---|
| Decisions checked | [X] | [X] |

Signed: Fahad (fahad)  Jahanzaib (jahanzaib)
