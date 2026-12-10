# Fanalists-style demo

A fictitious football club's fan data, generated with SQL, in the shape of a Fanalists
customer database. It exists so that `docker compose up` has a source to query without any
real data.

| File | Purpose |
| --- | --- |
| `sql/01_demo_schema.sql` | Creates the `demo` database: raw tables (`demo.*`, 25,000 fans with ~70% marketing consent, events, attendance, orders), the Padhoc views (`padhoc.*`) and the read-only role `padhoc_reader` (password `reader`). Loaded automatically by the Postgres containers in `deploy/`. |
| `catalog.yaml` | The catalog for the `padhoc.*` views: datasets, columns with exportable/pii flags, segments (`active_fan`, `gold_tier`, `recent_signup`), glossary and example queries. Published by `padhoc-server demo-seed`. |

The views are the policy. `padhoc.marketing_contacts` only contains fans with marketing
consent; `padhoc.service_contacts` contains everyone and is released only for the `service`
and `legal_notice` purposes; `internal_score` is in the view (so it can be filtered on) but
marked non-exportable in the catalog. A few generated rows have invalid e-mail addresses or
differ only in case and whitespace, so previews and snapshots show invalid and duplicate counts.

The contact datasets name `fan_id` as their `person_column`: questions count fans by it, not by
e-mail address. Here every fan has an address, so the totals are the same either way. In a
view where some people have none, the person column is what keeps them in the numbers; a list
still holds only people with a key.

Use it as a template for a real source: create a schema of views in your database, grant a
read-only role `USAGE` on the schema and `SELECT` on the views, write the catalog, and point a
source at it.
