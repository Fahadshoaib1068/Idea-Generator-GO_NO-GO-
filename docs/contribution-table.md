# Contribution table

This table is required at submission (Description Section 6, Guide Section 11.2) and must match the git history. The facts below were filled in from the repository on 2026-12-02. **Roll numbers and signatures are left for the members.** The hours are estimates from the commit times; adjust them if needed.

| Area | Member 1: Fahad Shoaib (`Fahadshoaib1068`), roll no. ________ | Member 2: Jahanzaib (`jahanzeb-niazi`), roll no. ________ |
|---|---|---|
| Modules owned | M1 gateway skeleton and shared contracts, M2 storage and cache, M3 orchestrator, M4 scouts, M5 tool layer. Phase 10: run budgets, CI manifest check, verdict evaluation and tuning, report draft | M6 knowledge base and M6i ingestion, M7 analyst, M8 ideation agents, M9 scorers, M10 scoring model and M10t fine-tuning, M11 verdict engine, M12 critic, M13 AgenticOps, M1 web UI, Docker images, CI image scan, Jenkinsfile |
| Pull requests authored / reviewed | Authored #1–#4, #23, #24, #25. Reviewed and approved #5–#9 | Authored #5–#9. Reviewed: none recorded on GitHub |
| Approximate hours (estimate, adjust) | about 16 h (2026-11-30: about 12 h; 2026-12-02: about 4 h, including reviews, merges and the Colab training run) | about 17 h (2026-12-01 evening to 2026-12-02 afternoon) |
| Signature | | |

Work on both accounts was AI-assisted (Claude Code). Every task is recorded in `docs/ai-usage-log.md`.

## Facts from the git history (dev, 2026-12-02, after #24)

Use these to fill in the table above. They are counted by GitHub account, not by person.

| | Fahad (`Fahadshoaib1068`) | Jahanzaib (`jahanzeb-niazi`) |
|---|---|---|
| Commits on dev | 37 (26 as Fahadshoaib1068 and 11 as Fahad Shoaib, the GitHub merge commits) | 30 |
| Pull requests authored | #1, #2, #3, #4, #23, #24, #25 | #5, #6, #7, #8, #9 |
| Pull requests reviewed (GitHub approval) | #5, #6, #7, #8, #9 | none recorded |

Check with `git shortlog -sne origin/dev` before signing, because later PRs change the counts.

## Running record (update as PRs merge)

| PR | Title | Author (GitHub) | Reviewer (GitHub) | Merged into | Notes |
|---|---|---|---|---|---|
| #1 | feat(foundation): establish project architecture and shared contracts | Fahadshoaib1068 | none recorded on GitHub | dev (2026-11-30) | Phase 1. AI-assisted (see AI-usage log) |
| #2 | feat(m2): profile, session and cache (PostgreSQL, auth, Redis) | Fahadshoaib1068 | none recorded on GitHub | dev (2026-11-30) | Phase 2. AI-assisted (see AI-usage log) |
| #3 | feat(m3): orchestrator (Discover/Validate state machines, budget, SSE) | Fahadshoaib1068 | none recorded on GitHub | dev (2026-11-30) | Phase 3. AI-assisted (see AI-usage log) |
| #4 | feat(m4,m5): scouts and controlled tool layer | Fahadshoaib1068 | none recorded on GitHub | dev (2026-11-30) | Phase 4. AI-assisted (see AI-usage log) |
| #5 | feat: Phase 5 knowledge base (M6) and ingestion (M6i) | jahanzeb-niazi | Fahadshoaib1068 (approved) | dev (2026-12-01) | AI-assisted |
| #6 | feat: Phase 6 niche and trend analyst (M7) and ideation agents (M8) | jahanzeb-niazi | Fahadshoaib1068 (approved) | dev (2026-12-01) | AI-assisted |
| #7 | feat: Phase 7 validation scorers (M9), scoring model (M10) and fine-tuning (M10t) | jahanzeb-niazi | Fahadshoaib1068 (approved) | dev (2026-12-02) | AI-assisted |
| #8 | feat: Phase 8 verdict engine (M11), critic and guardrails (M12), AgenticOps (M13) | jahanzeb-niazi | Fahadshoaib1068 (approved) | dev (2026-12-02) | AI-assisted |
| #9 | feat: Phase 9, M1 web UI, full integration and delivery pipeline | jahanzeb-niazi | Fahadshoaib1068 (approved) | dev (2026-12-02) | AI-assisted |
| #23 | feat: Phase 10, budgets, manifest check, verdict evaluation and tuning, review sheets | Fahadshoaib1068 | none recorded (merged by Fahadshoaib1068) | dev (2026-12-02) | AI-assisted |
| #24 | docs(readme): team roles (a), deliberate merge-conflict exercise | Fahadshoaib1068 | none recorded | dev (2026-12-02) | Merge-conflict exercise |
| #25 | docs(readme): team roles (b), deliberate merge-conflict exercise | Fahadshoaib1068 | _pending_ | _open_ | Conflict resolved in the PR |

Notes:

- GitHub accounts: Fahad `Fahadshoaib1068` (repository owner), Jahanzaib `jahanzeb-niazi` (collaborator).
- Commits made with an AI assistant are authored by the member whose account ran it. The team chose not to add an AI co-author trailer; the AI work is recorded in `docs/ai-usage-log.md` instead.
