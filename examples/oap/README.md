# Open Audience Protocol template

A source template for audience data in the shape of the
[Open Audience Protocol](https://openaudienceprotocol.io) (OAP v0.5, a working draft): canonical
tables per OAP entity, a model and policy views on top, and a catalog whose segments speak OAP's
vocabulary. An organisation whose lakehouse or database already holds OAP-shaped data gets an
agent that can segment and hand off lists without writing a catalog first.

| File | Purpose |
| --- | --- |
| `sql/01_oap_tables_postgres.sql` | The canonical tables in schema `oap` (profiles, profile identifiers, consents, organizations, places, events, offers, orders, tickets, signals) with 3,000 generated profiles. PostgreSQL only; in a lakehouse your pipeline lands these tables. |
| `sql/02_padhoc_views.sql` | The model (`oap_model`: primary e-mail, latest consent per purpose and channel, one row per profile) and the views Padhoc may see (`padhoc`). Runs unchanged on PostgreSQL and on Trino. |
| `sql/03_postgres_reader.sql` | PostgreSQL only: the read-only role `padhoc_reader` that sees the `padhoc` schema and nothing else. On Trino, grant the same with access control, as in `deploy/trino-dev/rules.json`. |
| `catalog.yaml` | Datasets, segments, glossary and example queries for the `padhoc` views. One catalog for both engines: segments write intervals as `INTERVAL '30' DAY`, which both read. |

## How OAP maps onto Padhoc

| OAP | Here |
| --- | --- |
| Profile with typed identifiers | `oap.profiles`, `oap.profile_identifiers`; the key column is the verified primary e-mail address |
| Consent record (purpose, status, channel, legal basis) | `oap.consents`; the views apply the latest record per purpose and channel, and a withdrawal recorded at the same moment as a grant wins |
| Purpose and channel | Padhoc purposes: `marketing` reads `fan_email_contacts` (marketing consent for e-mail), `advertising` reads `fan_ads_contacts` (a separate consent for ads), `service` and `legal_notice` read `fan_service_contacts` |
| Signals | Summarised per profile (`events_attended`, `last_scanned_at`, `membership_status`, ...) and per ticket in `fan_event_attendance` |
| Event, Offer, Order, Ticket | Joined into `fan_event_attendance`; orders give `total_spend`, which is non-exportable |

Timestamps in the views are facts (the last scan, the last purchase). Windows such as "the last
365 days" live in catalog segments relative to `:asof`, so a snapshot can be replayed.

## Segments

`active_fan`, `member`, `lapsed_member`, `abandoned_checkout`, `merch_buyer`, `new_fan` and
`engaged_by_email`, plus example queries that combine them with attendance: lapsed members who
still come, no-shows, concert-goers who have not been to a match for six months, and an ad
audience of active members.

## Try it

PostgreSQL:

```bash
createdb oap
psql oap -f sql/01_oap_tables_postgres.sql -f sql/02_padhoc_views.sql -f sql/03_postgres_reader.sql
```

Then, in the console: add a template with views schema `padhoc`, publish `catalog.yaml`, add the
purpose `advertising`, and add a source that connects as `padhoc_reader` (password `reader`) with
key column `email`.

Trino (lakehouse): land the `oap.*` tables in your catalog, run `sql/02_padhoc_views.sql` with
that catalog as the session catalog, give Padhoc's user `SELECT` on the `padhoc` schema only, and
add a Trino source with the same template. `api/tests/test_oap_template.py` does exactly this
against `deploy/docker-compose.trino.yml` and checks that both engines count the same people.

## What this template does not do

It does not map raw ticketing, access-control, webshop or membership data onto OAP, and it does
not resolve identities across sources. That is the pipeline's job (OAP connectors, dbt or
SQLMesh); this template starts where the canonical tables exist. OAP is a draft and may change
before 1.0; the tables follow the field names of its v0.5 example payload.
