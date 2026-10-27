# Fanalists-style demo

A fictitious football club's fan data, generated with SQL, in the shape of a Fanalists
customer database. It exists so that `docker compose up` has a source to query without any
real data.

| File | Purpose |
| --- | --- |
| `sql/01_demo_schema.sql` | Creates the `demo` database: raw tables (`demo.*`, 25,000 fans with ~70% marketing consent, events, attendance, orders), the Sealpod views (`sealpod.*`) and the read-only role `sealpod_reader` (password `reader`). Loaded automatically by the Postgres containers in `deploy/`. |
| `catalog.yaml` | The catalog for the `sealpod.*` views: datasets, columns with exportable/pii flags, segments (`active_fan`, `gold_tier`, `recent_signup`), glossary and example queries. Published by `sealpod-server demo-seed`. |

The views are the policy. `sealpod.marketing_contacts` only contains fans with marketing
consent; `sealpod.service_contacts` contains everyone and is released only for the `service`
and `legal_notice` purposes; `internal_score` is in the view (so it can be filtered on) but
marked non-exportable in the catalog. A few generated rows have invalid e-mail addresses or
differ only in case and whitespace, so previews and snapshots show invalid and duplicate counts.

Use it as a template for a real source: create a schema of views in your database, grant a
read-only role `USAGE` on the schema and `SELECT` on the views, write the catalog, and point a
source at it.
