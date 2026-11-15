# Development

## Prerequisites

- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- Node 22 and npm (console, TypeScript SDK)
- Docker with Compose (Postgres, S3-compatible storage, the demo source)

Or open the repository in the dev container (`.devcontainer/`), which has all three.

## First run

```bash
make dev                           # postgres:17 on :5433, RustFS (S3 API) on :9000, demo DB loaded
cp .env.example .env
#   PADHOC_DATABASE_URL=postgresql://padhoc:padhoc@localhost:5433/padhoc
#   PADHOC_MASTER_KEY=<output of: uv run padhoc-server keygen>
make install                       # uv sync + npm install (console, sdk/typescript)
make migrate                       # alembic + job-queue schema
make seed                          # demo workspace; prints an agent token and a service token
make api                           # API with reload on :8000; MCP at /mcp; console if built
make worker
make console                       # Vite dev server on :5173, proxies /api and /mcp to :8000
```

The dev Postgres hosts two databases: `padhoc` (metadata) and `demo` (the source, with the
`padhoc.*` views and a read-only role `padhoc_reader` / `reader`). Mailpit is available with
`docker compose -f deploy/docker-compose.dev.yml --profile mail up -d` and
`PADHOC_SMTP_URL=smtp://localhost:1025?starttls=false`.

## Layout

```
api/padhoc_api/        FastAPI app, routers, MCP server, CLI, demo seed
  routers/auth.py       setup, login, sessions, magic links, /me
  routers/workspaces.py members, tokens, purposes, settings, audit, inbox, preferences
  routers/sources.py    templates, catalog versions, sources, describe, datasets
  routers/agent.py      preview, snapshots, destinations, deliveries, carry grants (the agent surface)
  routers/analysis.py   questions and proposed segments (ADR 0013)
  routers/lists.py      living lists (ADR 0011)
  routers/feeds.py      the address a platform pulls an approved list from
  routers/approvals.py  humans only
  routers/admin.py      destinations, channels, deletion requests
  routers/grants.py     grants (service tokens), Brevo callback
  mcp_server.py         the nineteen tools; same services, same shapes
core/padhoc_core/
  config.py             PADHOC_* settings
  db/models.py          SQLAlchemy models; db/migrations/ Alembic
  crypto.py             master key, per-workspace keys, tokens, passwords
  storage.py            S3 (never overwrite) and in-memory storage
  catalog/              schema (pydantic) and introspection
  sqlcheck.py           the SQL validator (sqlglot)
  definitions/          structured questions and lists compiled to PostgreSQL or Trino SQL
  disclosure.py         k people per number and cell key perturbation (ADR 0013)
  adapters/             PostgreSQL and Trino: read-only connection, count, sample, streaming export
  rows.py, report.py    key processing, reports (exact and agent view), masking, k-anonymity
  sealing.py            rows → Parquet + membership index + signed manifest
  services/             all behaviour; routers and tasks call these
  destinations/         Brevo, Resend, S3 push, CSV conversion
  notify/               e-mail (SMTP / Resend API), Slack, signed webhooks
worker/padhoc_worker/
  tasks.py              export, derive, deliver, forward_notification, deletion, cleanup, polling
  delivery.py           push implementations per destination type
sdk/python/padhoc/     spec primitives (Apache-2.0), verifier, client, CLI
sdk/typescript/         the same for Node and browsers
console/                Vite + React + Tailwind + shadcn/ui
spec/                   the snapshot spec and fixtures
deploy/                 compose files, smoke test, DigitalOcean spec
examples/fanalists-demo demo database SQL and catalog YAML
examples/oap            Open Audience Protocol tables, policy views (PostgreSQL and Trino) and catalog
```

## Conventions

- **Services own behaviour.** A router or an MCP tool authenticates, resolves the workspace,
  calls a service, returns its dict. If you find yourself writing logic in a router, move it.
- **Outbox for jobs.** `outbox.enqueue(session, task, ...)` inside the transaction; the request
  dependency (or the worker's `runtime.commit`) commits and then defers. This avoids jobs that
  run before their rows exist.
- **Errors** are `PadhocError` subclasses with a stable `code`; the API maps them to
  `{"error": {"code", "message", "details"}}`, the MCP server to a tool error with the same
  text and the validator's hints.
- **No rows to agents, and no exact numbers.** Reports and views are built by
  `public_view`/`summary_view` functions in the services; add fields there, consciously. Views
  that tokens read take `for_agent`: a token gets the perturbed agent view, a person the exact
  numbers (ADR 0013).
- **Types and lint:** ruff (strict-ish rule set), mypy `strict`, Biome for TypeScript.
- **Tests:** `sdk/python/tests` and `core/tests` need nothing; `api/tests` need Postgres
  (`PADHOC_TEST_DATABASE_URL`, scratch databases are created and dropped) and run the job
  queue in memory with in-memory storage. `core/tests/test_storage.py::test_s3_*` runs when
  `PADHOC_TEST_S3_ENDPOINT` is set. The Trino tests run when `PADHOC_TEST_TRINO=localhost:18080`
  points at `docker compose -f deploy/docker-compose.trino.yml up -d`.
- **Agent interface snapshot:** `api/tests/snapshots/mcp_tools.json`. Regenerate on purpose
  with `UPDATE_SNAPSHOTS=1`.
- **Spec fixtures:** `make fixtures` regenerates `spec/fixtures/v1`; CI fails if they drift.

## Adding a migration

```bash
uv run python -c "from padhoc_core.db.migrate import revision; revision('postgresql+psycopg://padhoc:padhoc@localhost:5433/padhoc', 'describe the change')"
```

Review the generated file in `core/padhoc_core/db/migrations/versions/`; autogenerate does not
see data migrations or renamed columns.

## Releasing

Tag `vX.Y.Z` on `main`. The release workflow builds and signs the image (GHCR, cosign, SBOM),
publishes `padhoc` to PyPI with trusted publishing and `@padhoc/sdk` to npm with provenance.
Move the *Unreleased* section of `CHANGELOG.md` under the new version first.
