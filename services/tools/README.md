# M5 Tool Layer

The single controlled exit to the internet.

## Interfaces

- `POST /fetch`
- `GET /health`, `GET /ready`, `GET /metrics` (shared service kit)

## Depends on

- Internet (allow-listed domains only)

## Must have (Description Section 4)

- [ ] Connectors and domain allow-list
- [ ] Rate limits and robots.txt
- [ ] Response cache
- [ ] Sanitiser that strips instructions aimed at models
- [ ] NetworkPolicy: the only pods with internet egress

## Status

Phase 4: implemented. `config.py` (allow-list from `config/tool-layer.json`), `policy.py` (URL, redirect and DNS safety), `fetcher.py` (`ToolLayer`: cache, robots.txt, rate limits, retries, 429, size cap, sanitiser), `auth.py` (credentials live only here), `client.py` (`ToolClient`, `HttpToolClient`), `main.py` (`POST /fetch`). Docs: [docs/m4-m5-scouts-tools.md](../../docs/m4-m5-scouts-tools.md).
