# Working in this repository as an agent

This file is for coding agents (Claude Code, Codex, Cursor and friends). Humans: see
`CONTRIBUTING.md` and `docs/development.md`.

## Set up and verify in order

```bash
make dev                      # Postgres on :5433 and S3-compatible storage on :9000 (Docker)
uv sync --all-packages        # Python workspace: sdk/python, core, api, worker
cp .env.example .env          # then: PADHOC_DATABASE_URL=postgresql://padhoc:padhoc@localhost:5433/padhoc
uv run padhoc-server keygen  # paste into PADHOC_MASTER_KEY in .env
uv run padhoc-server migrate
uv run padhoc-server demo-seed   # prints an agent token and a service token
uv run padhoc-server serve       # :8000 — API, MCP at /mcp, console (after `cd console && npm run build`)
uv run padhoc-worker
```

Checks that must pass before you are done:

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy sdk/python/padhoc core/padhoc_core api/padhoc_api worker/padhoc_worker
PADHOC_TEST_DATABASE_URL=postgresql://padhoc:padhoc@localhost:5433/padhoc_test uv run pytest
cd console && npm run check && npm run typecheck && npm run build
cd sdk/typescript && npm run check && npm test && npm run build
cd deploy/cloudflare && npm run typecheck      # when you touch the Cloudflare Worker
```

## Map

- `core/padhoc_core/services/` is where behaviour lives; routers (`api/padhoc_api/routers/`)
  and MCP tools (`api/padhoc_api/mcp_server.py`) are thin and call the same functions. Keep
  it that way: a feature exists once, in a service.
- Jobs: services queue work with `outbox.enqueue(...)`; the request commits and then flushes.
  Never defer a job inside a transaction. Tasks live in `worker/padhoc_worker/tasks.py`.
- The sealing pipeline (`core/padhoc_core/sealing.py`) is pure: rows in, storage out. Test it
  without a database (`core/tests/test_sealing.py`).
- Spec primitives (canonical JSON, signing, keys, membership) live in the Apache-licensed
  `sdk/python/padhoc/`; the server imports them. Do not reimplement them in `core`.
- Storage has three implementations with one contract (`core/padhoc_core/storage.py`): S3,
  Postgres (`storage_postgres.py`, ADR 0014) and memory for tests. Anything that reads or
  writes files goes through `Storage`, never a bucket or the `stored_files` table directly.
- Deploy shapes live in `deploy/` and `.do/`. The DigitalOcean button template and
  `deploy/digitalocean/app.yaml` describe one app; `api/tests/test_deploy_specs.py` holds them
  together. A new setting needs no change for Cloudflare: every `PADHOC_*` variable reaches the
  container.
- The agent interface is pinned in `api/tests/snapshots/mcp_tools.json`. Changing a tool
  means updating the snapshot on purpose.

## Rules that are not negotiable

- Rows never enter a language model's context. Tool results are protected totals, masked
  examples and identifiers: every number describes at least k people and is perturbed with the
  cell key method in `disclosure.py` (ADR 0013); a sealed snapshot is exact only for people
  (tokens get its perturbed `agent_view`: pass `for_agent` to the snapshot views). A
  file reaches an agent's sandbox only through a single-use delivery grant that works after a
  human, or a rule a human set (ADR 0010), approved that exact rendition for that destination
  (ADR 0009). If a change would put a row, or an unprotected number, in a tool result, stop.
- Agents describe what they want with structured definitions; Padhoc writes the SQL
  (`core/padhoc_core/definitions/`), and that SQL still passes `sqlcheck` and the read-only
  role. Agent SQL is a per-source admin switch. A question never takes SQL.
- Where data may go is an admin decision. Destinations are an allowlist of targets; an agent
  may propose one, only an admin activates it. There is no "deliver to this URL".
- Approvals are made by humans, or by rules that owners and admins set on a destination; a rule
  decides on one sealed file, never on a definition. A human decides logged in to Padhoc, or in a
  connected app whose server passes it on with an approval key (ADR 0017). That key reads exact
  numbers and does nothing but approvals; agent, service and admin tokens cannot approve, and only
  a logged-in owner or admin creates the key. Do not add a tool for approving or setting rules.
- Padhoc does not sync. A delivery moves one approved file once. A list stays current because
  the agent refreshes a living list (each refresh is a new sealed snapshot and a new approval)
  and a feed serves the latest approved file; Padhoc keeps no schedule (ADR 0011). New
  platforms get a skill that agents run, not a worker that pushes rows; Padhoc-run transports
  only hand over a reference or drop a file.
- Nothing in storage is ever overwritten.
- No personal data, tokens or links in tests, fixtures, logs or commit messages.

## Conventions

- Python 3.12, `from __future__ import annotations`, type hints everywhere, ruff and mypy
  strict. Services raise `PadhocError` subclasses with stable `code`s.
- Keep files under ~400 lines; split by concern rather than by layer.
- Commit messages: short imperative subject, body explains why.
