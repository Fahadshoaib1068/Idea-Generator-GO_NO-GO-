# M1 Web UI

The browser interface: sign-up and profile, Discover and Validate, live agent progress, the verdict card, the approval prompt, history and comparison.

- It calls only the gateway (M1).
- The API address is read at runtime from `/config.js` and is never baked into the build.
- **Stack:** React 18, Vite 5 and TypeScript. Tests use Vitest and Testing Library. See ADR 0011.

## Must have (Description Section 4)

- [x] API address set at runtime: `/config.js`, which the Docker entrypoint writes from `API_BASE`
- [x] Login and profile screens (U1)
- [x] Discover results with verdicts (U2)
- [x] Live view of running agents, tool calls and spend (U3). SSE from `GET /runs/{id}/events` is read with `fetch`, because `EventSource` cannot send the bearer token.
- [x] Approval prompt for expensive steps (U4)
- [x] Clarifying questions and the verdict card: gates, six scores with evidence links, weights, confidence and stability (U5, U6)
- [x] "What would make this GO?" and version 2 (U7); "Challenge" a claim (U8)
- [x] History and side-by-side comparison (U9); the INSUFFICIENT EVIDENCE explanation (U10)
- [x] Component tests (`src/test/ui.test.tsx`, 9 tests)

## Run

The whole system, from the repository root:

```powershell
.venv\Scripts\python scripts\dev.py start
```

Only the UI, against a gateway on 8001:

```powershell
cd services/ui
npm install
npm run dev
```

- **CI steps:** `npm run typecheck`, `npm test` and `npm run build`.
- **Image:** `docker build -f services/ui/Dockerfile -t ui:<sha> services/ui`. Run it with `-e API_BASE=https://host/api/v1`.

| Path | Contents |
|---|---|
| `src/api.ts` | gateway client and SSE reader |
| `src/pages/` | screens |
| `src/components/` | `VerdictCard`, `RunView` |
