# 0012 — Lakehouse sources through Trino, with the policy in governed views

**Status:** accepted · **Date:** 2026-10-30 · **Builds on:** [0001](0001-sql-not-a-filter-language.md)

## Context

Organisations with a raw lakehouse (Iceberg, Delta or Hive tables on object storage) want an
agent to segment their audience and orchestrate deliveries, often with a canonical audience
model such as the Open Audience Protocol (profiles, consent per purpose and channel, events,
orders, tickets, signals) in between. PostgreSQL was the only source.

Three ways to reach a lakehouse were on the table:

- **Padhoc reads the files itself** (DuckDB on Iceberg or Delta). No warehouse needed, but
  there are no views and no grants between Padhoc and the data: Padhoc would become the policy
  engine that decides which rows and columns an agent may touch. ADR 0001 puts that policy in
  the data platform, enforced by its own access control, so a validator bug cannot leak what
  the platform never exposes.
- **A vendor's SQL endpoint** (Databricks SQL, Snowflake, BigQuery). Each has views and
  grants, but none can be run in a test, and each needs its own client.
- **Trino**, the open engine most lakehouses already query through or can add. It has views
  (definer rights), access control (file rules, OPA, Ranger), Iceberg and Delta connectors, a
  dialect sqlglot speaks and a thin client. It runs in Docker for tests.

## Decision

1. **Trino is the first lakehouse source.** A source has a type, `postgres` or `trino`; a Trino
   connection names a host, a port, a user, an optional password (HTTPS) and the catalog that
   holds the views schema.
2. **The policy stays in governed views.** The platform team publishes views in one schema
   (consent per purpose and channel, allowed columns) with definer rights, and gives Padhoc a
   user that may only `SELECT` there. Padhoc does not read raw tables or files. The connection
   test asks Trino whether that user could create a table, without creating one
   (`EXPLAIN (TYPE VALIDATE)`), and reports it like PostgreSQL's read-only check.
3. **The agent writes the source's dialect.** The validator parses and generates Trino SQL for
   Trino sources, with the same rules (one `SELECT`, catalog datasets per purpose, sensitive
   columns, `:asof`). Catalog segments are written in that dialect too
   (`INTERVAL '30' DAY`). `:asof` becomes a literal Trino can cast.
4. **One statement per export.** Trino plans a statement against one snapshot of every Iceberg
   or Delta table it reads, so a sealed file is still one moment in time. Parquet is still
   written by Padhoc: the snapshot is a copy, because table snapshots expire and erasure
   rewrites data files.
5. **Other engines follow the same shape.** Databricks SQL and Snowflake get adapters when a
   user needs them: a connection model, a dialect, the four adapter jobs, and governed views.

## Consequences

- New dependency `trino` (the Python client) in `padhoc-core`; `deploy/docker-compose.trino.yml`
  runs a Trino with a lakehouse catalog and a reader that sees only the views schema, and the
  tests in `core/tests/test_trino.py` and `api/tests/test_trino_source.py` run against it when
  `PADHOC_TEST_TRINO` is set.
- The manifest's `source.type` says `trino`; nothing else in the spec changes.
- Trino has no read-only session switch. If the platform gives Padhoc a user that can write,
  the connection test says so and the validator is the only lock left, as it would be with a
  PostgreSQL superuser. The documentation says to fix the grant.
- What a lakehouse organisation still has to build is the modelling: raw data into a canonical
  model, identity and consent per channel, and the views. Padhoc can ship a template for a
  canonical model (see `examples/oap`), not the pipeline that fills it.
