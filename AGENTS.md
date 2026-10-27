# Working in this repository as an agent

This file is for coding agents (Claude Code, Codex, Cursor and friends). Humans: see
`CONTRIBUTING.md` and `docs/development.md`.

## Set up and verify in order

```bash
make dev                      # Postgres on :5433 and S3-compatible storage on :9000 (Docker)
uv sync --all-packages        # Python workspace: sdk/python, core, api, worker
cp .env.example .env          # then: SEALPOD_DATABASE_URL=postgresql://sealpod:sealpod@localhost:5433/sealpod
uv run sealpod-server keygen  # paste into SEALPOD_MASTER_KEY in .env
uv run sealpod-server migrate
uv run sealpod-server demo-seed   # prints an agent token and a service token
uv run sealpod-server serve       # :8000 — API, MCP at /mcp, console (after `cd console && npm run build`)
uv run sealpod-worker
```

Checks that must pass before you are done:

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy sdk/python/sealpod core/sealpod_core api/sealpod_api worker/sealpod_worker
SEALPOD_TEST_DATABASE_URL=postgresql://sealpod:sealpod@localhost:5433/sealpod_test uv run pytest
cd console && npm run check && npm run typecheck && npm run build
cd sdk/typescript && npm run check && npm test && npm run build
```

## Map

- `core/sealpod_core/services/` is where behaviour lives; routers (`api/sealpod_api/routers/`)
  and MCP tools (`api/sealpod_api/mcp_server.py`) are thin and call the same functions. Keep
  it that way: a feature exists once, in a service.
- Jobs: services queue work with `outbox.enqueue(...)`; the request commits and then flushes.
  Never defer a job inside a transaction. Tasks live in `worker/sealpod_worker/tasks.py`.
- The sealing pipeline (`core/sealpod_core/sealing.py`) is pure: rows in, storage out. Test it
  without a database (`core/tests/test_sealing.py`).
- Spec primitives (canonical JSON, signing, keys, membership) live in the Apache-licensed
  `sdk/python/sealpod/`; the server imports them. Do not reimplement them in `core`.
- The agent interface is pinned in `api/tests/snapshots/mcp_tools.json`. Changing a tool
  means updating the snapshot on purpose.

## Rules that are not negotiable

- Agents never get rows, URLs or credentials. Reports are counts, distributions and masked
  examples. If a change would show an agent a row, stop.
- Destinations are configured by admins only; there is no "deliver to this URL".
- Approvals are made by logged-in humans only; tokens cannot approve. Do not add a tool for it.
- Nothing in storage is ever overwritten.
- No personal data, tokens or links in tests, fixtures, logs or commit messages.

## Conventions

- Python 3.12, `from __future__ import annotations`, type hints everywhere, ruff and mypy
  strict. Services raise `SealpodError` subclasses with stable `code`s.
- Keep files under ~400 lines; split by concern rather than by layer.
- Commit messages: short imperative subject, body explains why.
