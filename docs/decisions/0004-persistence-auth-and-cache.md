# 0004: Persistence, authentication and cache design (M2)

- **Status:** Proposed (needs approval from both members)
- **Date:** 2026-11-30
- **Builds on:** ADR 0001 (Python/FastAPI, layered backend) and ADR 0002 (shared schemas). Neither is changed.

## Context

The guide requires Postgres for users, profiles, ideas, versions and runs, and Redis for cached verdicts and retrieval. It specifies migrations, cache keys that include the profile and rubric versions, visible cache hits, and a layered backend. The development laptop cannot run PostgreSQL or Redis, but the code and tests must still be meaningful there.

## Options

- **Database access:**
  1. SQLAlchemy 2 (async) + Alembic
  2. Raw asyncpg + hand-written SQL migrations
  3. An ORM-lite such as SQLModel
- **Password hashing:**
  1. Argon2id
  2. bcrypt
  3. PBKDF2
- **Sessions:**
  1. Stateless signed JWT
  2. Server-side sessions in Redis
- **Cache testing:**
  1. An in-memory implementation plus fakeredis, with real Redis optional
  2. Mocks of the Redis client

## Decision

- **SQLAlchemy 2 async + Alembic.**
  - PostgreSQL through `asyncpg` in production. SQLite through `aiosqlite` for laptop runs and the always-on tests.
  - Portable column types. Closed sets are strings with CHECK constraints, not native enums, which keeps migrations simple and portable.
  - JSON columns become `JSONB` on PostgreSQL, and timestamps are UTC-aware.
- **One transaction per request**, opened in a FastAPI dependency. Repositories flush but never commit.
- **Argon2id** (argon2-cffi defaults). Hashes are upgraded on login when the parameters change. An equal-cost dummy verification runs for unknown emails.
- **Stateless HS256 JWT access tokens** (`sub`, `iat`, `exp`, `iss`, `aud`, `typ`), 60 minutes by default.
  - The secret comes from `JWT_SECRET`, at least 32 characters, and is required in production.
  - There are no refresh tokens or server-side revocation yet. A deleted user's tokens are rejected because the user is looked up on each request.
- **Cache:** a small `Cache` protocol with `RedisCache` and `InMemoryCache` implementations, plus typed `VerdictCache` and `RetrievalCache`.
  - Invalidation is primarily **by version in the key**: profile, rubric, weights and engine versions for verdicts, and the index version for retrieval.
  - Explicit prefix deletes and TTLs handle housekeeping.
- **Production guard:** with `ENVIRONMENT=production`, the gateway refuses to start unless PostgreSQL, Redis and a JWT secret are configured and auto-create is off.

## Why

- SQLAlchemy and Alembic give reviewed, reversible migrations and let the same repository tests run on SQLite (always) and PostgreSQL (integration).
- Argon2id is the current OWASP first choice for password storage.
- JWT keeps the gateway stateless, so the autoscaled API Deployment needs no sticky sessions.
- Version-in-key invalidation can't serve a stale verdict after a rule change. That is the failure the guide's "common mistakes" list warns about.

## Cost and risks

- SQLite and PostgreSQL differ (JSONB, timestamptz, error types). **The PostgreSQL and Redis paths are not yet verified on real services.** The integration tests and Compose file are ready for that run.
- JWTs cannot be revoked before they expire. If that matters later, add a short lifetime plus a refresh token, or a Redis deny-list.
- Login has no rate limit yet. The gateway rate limiting from the M1 must-have list is still to do.

## Schema and contract changes

- `RunStatus.cache_hit` (bool, default false) was added to make cache hits visible. This is an addition only: no field was renamed or removed.
- `ProfileUpdate` and every other public schema are unchanged.

## AI use

Drafted by an AI coding assistant (Claude Code). The team must review the options and the decision.

## Approval

Change the status to **Accepted** once both members have read this record and agree with it.

- [ ] Fahad (`Fahadshoaib1068`), date: ________
- [ ] Jahanzaib (`jahanzeb-niazi`), date: ________
