# Padhoc

**Data handoffs for AI agents, on a platform you host.** Agents move data through Padhoc: to
another agent, or into the systems they work with. An agent asks a question of your data;
Padhoc runs it read-only, freezes the answer as Parquet plus a signed manifest, a human
approves exactly that file for exactly one destination, and every step lands in an audit log.
Rows never enter the model's context: the agent sees protected counts and totals (each
describes at least k people and carries consistent noise), distributions and masked examples,
and passes on identifiers.

> **Status: alpha.** The whole chain works end to end (PostgreSQL or Trino source → sealed
> snapshot → approval by a person or a rule → Brevo / Resend / S3 / pull-by-grant / feed /
> agent-carried) and is covered by tests, but the API, the
> console and the spec may still change before 1.0. Expect rough edges and tell us about them.

```
   agent (MCP)            Padhoc                                      destination
   ───────────            ────────────────────────────────────────     ───────────
   describe_source  ───►  catalog: datasets, column roles, segments
   analyze          ───►  totals per group; every number ≥ k people, perturbed
   preview_query    ───►  definition ─► SQL Padhoc writes ─► validate, count, masked sample
   create_snapshot  ───►  REPEATABLE READ export ─► Parquet ─► seal ─► manifest + signature
   get_snapshot     ◄───  report: perturbed counts, distributions, examples, diff
   deliver_snapshot ───►  approval request ─► a person, or a rule a person set, approves
                          worker pushes (Brevo, Resend, S3) ──────────►  or consumer pulls via grant
                          or feed, or the agent carries it with a single-use grant
                          audit log: who, what, which fingerprint, when
```

## Why

- **At ten recipients an agent can paste the addresses. At a million it cannot**, and
  personal data does not belong in a language model's context anyway.
- **A human must approve *this* list**, which is only meaningful if the list cannot change
  afterwards. A snapshot is immutable; its fingerprint changes when one byte does.
- **Afterwards you must be able to show** who was on the list, from which data, with which
  query, approved by whom. The manifest, the signature and the membership index are that proof,
  and they outlive the data.

Padhoc is the platform agents hand data through, and the provenance layer between a database
and whatever acts on a list: an ESP, an ad platform, a finance process, another agent. Because
you host it, you decide what an agent may do with every file. It is not an ETL tool, not
reverse ETL, not a
sender and not a consent store. See [docs/architecture.md](docs/architecture.md) for the
boundaries and [padhoc.md](padhoc.md) for the original concept brief (Dutch).

## Quickstart (15 minutes, nothing external)

```bash
git clone https://github.com/padhoc/padhoc && cd padhoc
docker compose -f deploy/docker-compose.yml up -d --build
docker compose -f deploy/docker-compose.yml logs api | grep -A2 "one-time link"   # create the first admin
docker compose -f deploy/docker-compose.yml run --rm seed                           # demo workspace + tokens
open http://localhost:8000
```

The stack contains the API with the console and the MCP server, a worker, Postgres,
S3-compatible storage (RustFS), and a demo database in the style of a Fanalists customer: fans,
events, orders and marketing consent, with the Padhoc views already in place. The seed command
prints an **agent token** and a **service token**. Add Mailpit with `--profile mail`.

Point an MCP client at it:

```json
{
  "mcpServers": {
    "padhoc": {
      "type": "http",
      "url": "http://localhost:8000/mcp",
      "headers": { "Authorization": "Bearer ph_agent_…" }
    }
  }
}
```

Then ask your agent: *"Build an audience of active Dutch fans in the gold tier and deliver it
to Brevo as 'October newsletter'"*. It will explore the catalog, preview, create a snapshot,
and request delivery; you approve in the console at `/w/<workspace>/inbox`.

## What is in the box

| Directory | Contents | License |
| --- | --- | --- |
| `api/` | FastAPI: REST, MCP server (19 tools), login, console hosting, `padhoc-server` CLI | AGPL-3.0 |
| `worker/` | Exports with a server-side cursor in one REPEATABLE READ transaction, sealing, deliveries, notifications, cleanup | AGPL-3.0 |
| `core/` | Shared server code: models, migrations, crypto, storage, catalog, SQL validation, services | AGPL-3.0 |
| `console/` | Vite + React + Tailwind + shadcn/ui admin console, served by the API as one container | AGPL-3.0 |
| `spec/` | The snapshot spec: manifest, signature, membership index, key rules, fixtures | Apache-2.0 |
| `sdk/python/` | `pip install padhoc`: verify, fetch via grant, `padhoc verify` CLI, agent client | Apache-2.0 |
| `sdk/typescript/` | `npm i @padhoc/sdk`: the same for Node and browsers | Apache-2.0 |
| `deploy/` | Docker Compose (quickstart and dev), DigitalOcean App Platform and Cloudflare deploys, smoke test | AGPL-3.0 |
| `examples/` | Demo database and catalog YAML; an Open Audience Protocol template for PostgreSQL and Trino | AGPL-3.0 |
| `docs/` | Architecture, development, deployment, configuration, threat model, ADRs | CC-BY-4.0 |

The core is AGPL-3.0 so that anyone offering Padhoc as a service shares their changes; the
spec and SDKs are Apache-2.0 so that anyone can adopt the format and verify snapshots freely.
Code that only the hosted service needs (sign-up, billing, per-workspace limits) lives in a
separate private repository; nothing in this repository depends on it. Contributors sign a CLA
that keeps room for commercial licensing of the core; we say that out loud so nobody is
surprised later.

## How the safety works

The guarantees are in the system, not in instructions to the agent:

- **Read-only, enforced by the database.** A read-only role on a separate schema of views. The
  views *are* the policy: consent filters and allowed columns live there.
- **A catalog per source template** says which datasets exist, which columns are exportable
  or personal, which purposes each dataset is released for. What is not in the catalog does
  not exist for the agent.
- **Structured questions and lists** (ADR 0013): agents name catalog fields and conditions,
  Padhoc writes the SQL. Answers are protected totals: cells below k people are withheld and
  every number moves by consistent noise, so subtracting two answers reveals no one. Lists use
  the same conditions, with a holdout to measure what a send did. Agent SQL is an admin switch
  per source; agents propose segments for what a definition cannot say.
- **Structural SQL validation** (sqlglot): one `SELECT`, only catalog datasets released for
  the purpose, the key column in a list's output, no non-deterministic functions (`now()`
  becomes a recorded `:asof`), segments as `{{segment:name}}` macros, for the SQL Padhoc writes
  as for agent SQL. Rejections explain what to fix.
- **No rows in the model, ever.** Reports carry perturbed counts, distributions of
  low-cardinality columns, five masked examples (`j***@example.org`) and warnings; below a
  k-anonymity threshold (default 100 rows) only that the list is smaller. A sealed snapshot is
  exact for the people who approve it and perturbed for tokens, and so are the counts a
  transport reports after delivery. An agent cannot compare an address or another PII column
  with a value it chose, so a count never answers a question about one person. When an agent
  carries a delivery itself, it
  redeems a single-use grant in its sandbox, so the file never passes through the model
  ([ADR 0009](docs/decisions/0009-agents-carry-deliveries.md)).
- **Only destinations an admin activated.** A destination is a platform and account on an
  allowlist; an agent can pick one by name, or propose one that does nothing until an admin
  activates it. There is no "send to this URL".
- **Approval by a human, or a rule a human set, bound to the fingerprint and the destination.**
  Agent tokens cannot approve or set rules; there is no tool for it. A person decides in the
  console, which an agent can link to, or in your own app, whose server passes the decision on
  with an approval key ([guide](docs/approve-in-your-app.md),
  [ADR 0017](docs/decisions/0017-approval-keys.md)). A rule decides on one
  sealed file: purpose, row bounds, columns, how far the list moved since a person last approved
  it, and how many files a day ([ADR 0010](docs/decisions/0010-approval-rules.md)).
- **Hash and signature checks on every transfer**, by consumers that need not trust the API.
- **Short retention** (7 days by default); afterwards the data is gone and the proof stays.

Read [docs/threat-model.md](docs/threat-model.md) for what this does and does not protect
against.

## Develop

```bash
make dev        # Postgres (:5433) and S3-compatible storage (:9000) in Docker
cp .env.example .env && padhoc-server keygen   # put the key in .env, DB URL on port 5433
make install    # uv workspace + console + TypeScript SDK
make migrate seed
make api        # http://localhost:8000 (API, MCP, built console)
make worker
make console    # http://localhost:5173 with hot reload
make test lint typecheck
```

`AGENTS.md` tells a coding agent how to work in this repository. See
[docs/development.md](docs/development.md) for the details and
[CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

## Deploy

[![Deploy to DigitalOcean](https://www.deploytodo.com/do-btn-blue.svg)](https://cloud.digitalocean.com/apps/new?repo=https://github.com/padhoc/padhoc/tree/main)

One container image runs everything: `padhoc-server serve` for the API, MCP and console,
`padhoc-worker` for the background work, `padhoc-server migrate` before a release. Small
installs run it as one container that keeps its files in Postgres
([ADR 0014](docs/decisions/0014-one-container-installs.md)), which is what the deploys below
create; larger ones add a bucket and a separate worker.

- **DigitalOcean App Platform**: the button above, or `deploy/digitalocean/deploy.sh --repo
  <you>/padhoc` for a fork. One web component and a dev database, about $17 a month; the only
  value to fill in is the master key.
- **Cloudflare**: a Worker and a container in `deploy/cloudflare/`, with Postgres from Supabase,
  Neon or DigitalOcean.
- **Anywhere else** that runs a container: Compose, Fly.io, Railway, Render, Kubernetes.

See [docs/deployment.md](docs/deployment.md) for the details and for growing into a managed
database, a bucket and a separate worker.

## Roadmap

M0 foundation, M1 source and catalog, M2 snapshots and MCP, M3 grants and retention, M4
deliveries and approval, M5 console are all in this repository, and so are agent-carried
deliveries ([ADR 0009](docs/decisions/0009-agents-carry-deliveries.md)), approval rules
([ADR 0010](docs/decisions/0010-approval-rules.md)), living lists and feeds
([ADR 0011](docs/decisions/0011-living-lists-and-feeds.md)), Trino as a lakehouse source
([ADR 0012](docs/decisions/0012-lakehouse-sources-through-trino.md)) and structured questions
and lists with protected numbers
([ADR 0013](docs/decisions/0013-structured-questions-and-lists.md)). Next, in rough order:
delta files for platforms with add and remove APIs, consent and outcomes flowing back as
suppression, Databricks SQL, Snowflake, ClickHouse and Shopify sources (sources without SQL
compile the same definitions to their own API), Rondo as a destination, bring-your-own-bucket
and worker, OIDC login, and the hosted version. Milestones live on GitHub.

## License

AGPL-3.0-only for the core (`LICENSE`), Apache-2.0 for `spec/` and `sdk/` (`LICENSE-APACHE`),
CC-BY-4.0 for `docs/`. "Padhoc" is a trademark of its maintainer; the code is open, the name
protects the hosted service.
