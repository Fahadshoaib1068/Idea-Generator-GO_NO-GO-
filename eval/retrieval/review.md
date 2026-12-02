# Retrieval queries: review sheet

**Status: AI pre-review done (Claude, 2026-12-02). Waiting for both members to check and sign.**

The 26 queries in `queries.json` were drafted with AI help. The Guide (Section 10) and the description (M6) ask for hand-written queries checked by people. For each query below, the AI pre-review looked at the card names marked relevant and flagged the ones that look off-topic or doubtful. It did not change `queries.json` or the baseline.

For each row, open the flagged cards in `cards.jsonl` and choose one:
- keep them
- remove them from `relevant`
- add cards that are missing

Then tick your column. If you change `queries.json`, re-run the gate (`pytest eval/retrieval -q`) and update `baseline.json` in the same pull request.

| Query | Relevant | AI pre-review | Fahad | Jahanzaib |
|---|---|---|---|---|
| q01 free invoice generator for freelancers | 19 | Looks right. Check `OQELORA` and `QuotesForge` (quotes rather than invoices?). `midday-ai/midday` is broader but includes invoicing. | [ ] | [ ] |
| q02 track my personal spending and expenses | 17 | Mostly right. `OQELORA` also appears in q01, so check what it is. `Turbobulls v2.0` looks like trading, not spending. | [ ] | [ ] |
| q03 build an ATS-friendly resume | 5 | Right. `Awesome-PhD-CV` is CV templates with no ATS angle, so it's doubtful. | [ ] | [ ] |
| q04 app to learn vocabulary in a foreign language | 16 | Right. "Free audiobooks with synchronised text" is borderline. | [ ] | [ ] |
| q05 spaced repetition flashcards app | 4 | `Ricotta` and `read-frog` are language tools. Check whether they really use spaced repetition. Other flashcard cards may be missing. | [ ] | [ ] |
| q06 kanban board for task management | 4 | Right. "Scrum-ban" is an article, which is acceptable. | [ ] | [ ] |
| q07 open source time tracking for freelancers | 14 | Mostly right. `ZipBooks` and `Bx` are invoicing first, so they're borderline. | [ ] | [ ] |
| q08 app to save and find cooking recipes | 7 | `drinks_cocktails_recipes` and `react_listify` are doubtful. | [ ] | [ ] |
| q09 organise and rename screenshots on a Mac | 2 | Right. | [ ] | [ ] |
| q10 note-taking app | 33 | Right (a broad query). | [ ] | [ ] |
| q11 open-source CRM for small business sales | 17 | Right. `ai-crm-agents` is borderline. | [ ] | [ ] |
| q12 personal CRM to remember friends and family | 7 | Right. | [ ] | [ ] |
| q13 online appointment booking for salons and clinics | 5 | Check `TwoBucket`. The others are right. | [ ] | [ ] |
| q14 plan a group trip with friends | 9 | `Milo - Friendly Agenda`, `Snowly` and `Calenday` may be general calendars. | [ ] | [ ] |
| q15 check a website for WCAG accessibility problems | 8 | Right. | [ ] | [ ] |
| q16 make PDF documents readable by screen readers | 2 | Right. | [ ] | [ ] |
| q17 desktop SQL client for Postgres and MySQL | 5 | Right. `Pocket Studio for Supabase` is Postgres-only, so it's borderline. | [ ] | [ ] |
| q18 Beekeeper Studio (exact name) | 1 | Right. | [ ] | [ ] |
| q19 scan Kubernetes clusters for security misconfigurations | 2 | Right. | [ ] | [ ] |
| q20 GUI to manage Kubernetes clusters | 3 | Right. `podman-desktop` is borderline. | [ ] | [ ] |
| q21 list of open source alternatives to paid SaaS tools | 3 | Right. | [ ] | [ ] |
| q22 self-hosted replacement for Google Analytics | 8 | Right. | [ ] | [ ] |
| q23 privacy-focused email client | 5 | `agentic-inbox` and `inbox-zero` are AI inbox tools, not privacy clients, so they're doubtful. | [ ] | [ ] |
| q24 shared inbox for customer support teams | 5 | Right. `SparrowDesk Phone Calls` is borderline. | [ ] | [ ] |
| q25 pomodoro timer to focus together with friends | 1 | Right. | [ ] | [ ] |
| q26 GitOps continuous deployment to Kubernetes | 1 | Right. Check whether a Flux card exists. | [ ] | [ ] |

**Summary of the pre-review:**
- 11 queries look right as they are.
- 15 have one or more cards to confirm, most of them only borderline.
- No query looks wrong overall.

Signed (after checking): Fahad ________  Jahanzaib ________
