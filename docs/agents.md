# Using Padhoc from an agent

Padhoc exposes nineteen MCP tools over streamable HTTP at `/mcp`, authenticated with an agent
token in the `Authorization` header. The same functions exist as REST endpoints under
`/api/v1/workspaces/{workspace_id}/…` with identical JSON shapes, idempotency keys and error
codes; `GET /api/v1/me` tells a token which workspace it belongs to.

## Connect

Claude Desktop / Claude Code / any MCP client that speaks streamable HTTP:

```json
{
  "mcpServers": {
    "padhoc": {
      "type": "http",
      "url": "https://padhoc.example.com/mcp",
      "headers": { "Authorization": "Bearer ph_agent_…" }
    }
  }
}
```

Create agent tokens in the console under *Tokens*. A token can be limited to specific sources
and purposes; an agent working for customer A then cannot see customer B.

## The tools

| Tool | What it does |
| --- | --- |
| `list_sources` | Sources the token may query, with key column, key type and row limit |
| `describe_source(source)` | The catalog: datasets, columns with their roles (filter, group_by, measures), relations, segments, glossary, example definitions. Never rows. |
| `get_dataset(source, dataset)` | Full detail of one dataset |
| `analyze(source, purpose, measures, by?, where?, dataset?)` | Asks a question: protected totals per group. Every number describes at least k people and is perturbed. Stored with an id you can cite. |
| `preview_query(source, purpose, definition?, query?)` | Compiles a list definition or a file of rows (or checks SQL where the source allows it) and runs a trial: approximate count, distributions (not for a file of rows), masked examples, the SQL Padhoc wrote and a sentence. Nothing is stored. |
| `create_snapshot(source, purpose, definition?, query?, ttl_days?, parent_id?, idempotency_key?)` | Materializes a sealed snapshot; returns `queued` |
| `get_snapshot(snapshot_id)` | Status, report, deliveries, diff with the parent |
| `list_snapshots(source?, status?, purpose?, limit?)` | Recent snapshots |
| `list_destinations()` | Activated destinations with accepted key types, transport (`padhoc`, `agent`, `feed`) and their approval rules |
| `deliver_snapshot(snapshot_id, destination, list_name, rationale?, questions?, idempotency_key?)` | Requests delivery with your reasoning and the questions behind it; renders the file when the destination has a format, then a rule or a person decides |
| `get_delivery(delivery_id)` | `rendering`, `pending_approval`, `approved`, `queued`, `delivering`, `delivered`, `rejected`, `failed`, `expired`, with the rule check; while it waits for a person, `review_url` is the page to send them to |
| `request_delivery_grant(delivery_id)` | For approved deliveries to `agent` destinations: a single-use grant the SDK redeems in your sandbox |
| `confirm_delivery(delivery_id, outcome, …)` | Records the platform's answer after you carried a delivery |
| `propose_destination(…)` | Proposes a platform account; it does nothing until an admin activates it |
| `propose_segment(source, slug, name, definition, datasets, …)` | Proposes a SQL condition as a segment; it does nothing until an admin publishes it |
| `save_list(source, purpose, name, definition?, query?, destination?)` | Saves a living list; saving again under the same name changes it |
| `list_lists()` / `get_list(list)` | Living lists; one list with its last refreshes, entered and left, and how each delivery was approved |
| `refresh_list(list)` | Seals the list's query again as a child of its last snapshot; delivers it when sealed if the list has a destination |

There is deliberately no tool to download data, to approve, to set approval rules, to activate
a destination or to read a feed's address. Those belong to service tokens, admins and
logged-in humans.

### Getting a person's approval

A delivery that waits for a person (`pending_approval`) has a `review_url`: the page in Padhoc
where somebody with the right role reads the request and decides, after signing in. Give them that
link. It approves nothing by itself, so it does no harm in a chat or an e-mail. Then poll
`get_delivery`; after a rejection `approval.comment` may say why.

If your agent lives in a product of your own, its people can approve there instead: the product's
server passes the decision on with an approval key. See
[approve-in-your-app.md](approve-in-your-app.md).

### Keeping a list current

Save the definition once with `save_list`, then call `refresh_list` whenever your own schedule
says so: Padhoc keeps none. Each refresh is a sealed child snapshot; if the list names a
destination, the delivery is requested as soon as it is sealed. Read the destination's rules in
`list_destinations`: with `max_change`, the first delivery of a list waits for a person, and
later refreshes pass by rule while they stay within that fraction of what the person approved.
A refresh that moved too far, or a new list name, goes to a person again
([ADR 0010](decisions/0010-approval-rules.md), [ADR 0011](decisions/0011-living-lists-and-feeds.md)).

### Carrying a delivery yourself

Destinations with transport `agent` are carried by the agent
([ADR 0009](decisions/0009-agents-carry-deliveries.md)). `deliver_snapshot` renders the file in
the platform's format; once a person, or a rule a person set, approves that rendition,
`request_delivery_grant` returns a single-use grant. Redeem it with the Padhoc SDK
(`padhoc redeem` or `redeem_delivery_grant`) in your sandbox, never in the conversation; your
code calls the platform's API, then `confirm_delivery` records what the platform answered. Only
tokens allowed to carry deliveries may request a grant. The `padhoc-deliver` skills in
`skills/` walk through it, with notes for Meta, Klaviyo and ActiveCampaign. When the platform
account you need is not a destination yet,
`propose_destination` proposes it; it does nothing until an admin activates it. Approving stays
with people and the rules they set. In the console an owner or admin activates a proposal on the
destination's page (Destinations, then Activate), or adds the account as "Carried by an agent",
and allows a token to carry deliveries when creating it (Settings, Tokens, Create token, "May
carry approved files itself"). A token's scopes do not change later: to let an agent carry,
give it a new token.

## Asking questions and building lists

Describe what you want with the catalog's fields; Padhoc writes the SQL
([ADR 0013](decisions/0013-structured-questions-and-lists.md)). A question and the list that
follows from it share the same `where`:

```json
analyze({"source": "demo-store", "purpose": "analysis",
  "measures": ["people", "orders.amount:sum"], "by": ["tier", "orders.ordered_at:month"],
  "where": [{"segment": "active_customer"}, {"field": "country", "in": ["NL", "BE"]}]})

create_snapshot({"source": "demo-store", "purpose": "marketing", "definition": {
  "where": [{"segment": "active_customer"}, {"field": "country", "in": ["NL", "BE"]},
            {"has": "orders", "where": [{"field": "category", "eq": "shoes"}], "within": "180d"}],
  "columns": ["first_name", "tier"], "holdout": 0.1}})
```

- Conditions: `{"field": …, <operator>: …}` with `eq`, `ne`, `in`, `not_in`, `gt`, `gte`, `lt`,
  `lte`, `between`, `is_null` or `within` (`30d`, `12w`, `6m`, `1y`, up to `:asof`);
  `{"segment": slug}`; `{"has" | "has_no": dataset, "where": […], "within": …}` with
  `min_count` or a `total` and a comparison; `{"any": […]}`; `{"not": …}`. `ne`, `not_in` and
  `not` follow SQL: rows where the column is empty do not match them; add an `is_null`
  condition in an `any` to include those.
- Measures: `people`, `<dataset>:count`, `<column>:sum`, `<column>:avg`. No min or max: those
  are one person's value. Dimensions: a column, `<column>:<grain>` (day, week, month, quarter,
  year), numeric buckets the catalog defines, `segment:<slug>`. At most one related dataset per
  question; it is totalled per person before it meets anything else, so nothing double-counts.
- Column roles in `describe_source` say what each column may do. Identifiers (`*_id`) only
  join; PII and the key column only take `is_null`; non-exportable columns filter but never
  leave.
- Who counts as one person: each dataset says `counts_people_by`, and each answer `counted_by`.
  It is the person column the catalog names for the dataset (a customer id, say), or else the
  source's key. With a person column a question counts everyone, also people without a key;
  counted by the key, people without one are in no number, and the answer warns about it
  unless the catalog says every row has one. A list always holds only people with a valid key,
  so it can be smaller than the question that led to it; a condition
  `{"field": "<key>", "is_null": false}` asks how many that is
  ([ADR 0015](decisions/0015-questions-count-by-person-column.md)).
- Datasets with many rows per person (orders, order lines) say `counts_rows_by`. Ask about one
  directly, without a related dataset: `<dataset>:count` counts its rows, sums add up each
  person's rows, and a row that names no person counts as one person, so `people` there is
  named people plus unnamed rows and the answer says `counted_by: <person>, else <row>`.
- Answers: cells with fewer than k people are withheld; counts move by up to ±2 and totals by up
  to the largest single contribution, the same way every time the same people are counted.
  Draw charts and write conclusions from the cells in your own environment.
- A `holdout` keeps a fixed share of people off the list, chosen by a hash of their key, so a
  refresh holds out the same people and you can measure the effect of a send.
- A file of rows: `"per": "row"` makes a file with one row per row of a dataset instead of one
  per person, for example every order line of a month as a dataset for a partner
  ([ADR 0016](decisions/0016-files-of-rows.md)). The dataset must say `counts_rows_by`; an
  admin names its `row_column` in the catalog. Only the `columns` you list leave. Padhoc keeps
  the key inside to record whose rows the file holds, and joins it from the related dataset
  that has it when the rows do not (`people` names that dataset if there is more than one).
  Rows of people without a key are left out; rows that name nobody stay. You see the number of
  people and of rows, perturbed per person, and masked examples, but no distributions: ask
  `analyze` for those. A file of rows goes to S3, feed and plain agent destinations, as CSV;
  e-mail platforms, hashed audience recipes and pull destinations refuse it. No holdout.

  ```
  preview_query(source="shop", purpose="partners", definition={
    "per": "row", "dataset": "order_lines",
    "where": [{"field": "ordered_at", "gte": "2026-11-01"},
              {"field": "ordered_at", "lt": "2026-12-01"}],
    "columns": ["order_id", "ordered_at", "product", "quantity", "amount"]})
  ```
- When a definition cannot say it (a sequence, a ratio of two totals), `propose_segment` with a
  SQL condition and explain why; an admin publishes it.

## Writing SQL (where the source allows it)

An admin can let a source accept agent SQL for lists (`agent_sql`). The rules:

- One `SELECT`; CTEs and subqueries are fine, `UNION` is not (yet). Name columns with `AS`:
  column alias lists (`WITH c(x) AS …`, `(…) AS t(x)`) rename by position and are rejected.
- Only datasets from the catalog that are released for the purpose; no schema prefix needed.
- The key column must be in the output; only exportable columns may be selected (others may be
  used in `WHERE`). Select the key column as it is, without functions or casts: Padhoc
  normalizes keys itself. A column named like a PII column must be that column (`lower`,
  `upper`, `trim` and casts are fine); a column computed from one gets a name of its own and
  shows as `***` in examples.
- `{{segment:slug}}` expands to the catalog's definition. `:asof`, `now()`, `CURRENT_DATE` all
  become one recorded timestamp so the query can be replayed.
- Functions come from an allow-list of common aggregate, text, number and date functions;
  `random()`, `gen_random_uuid()` and friends are rejected; `LIMIT` without `ORDER BY` gets a
  warning.
- Preview first. A snapshot costs a human's attention when it is delivered.

## Reading a report

```json
{
  "rows": {"count": 12296, "source_rows": 12500, "invalid": 129, "duplicates": 75},
  "distributions": {"country": {"values": [{"value": "NL", "count": 9000}, …]}, "_email_domain": {…}},
  "examples": [{"email": "f***@example.org", "first_name": "L***", "country": "NL"}],
  "warnings": ["129 of 12500 rows (1.0%) have an invalid key and were dropped"],
  "diff": {"parent_id": "…", "added": 0, "removed": 6547, "unchanged": 5749},
  "suppressed": false,
  "perturbed": true
}
```

Every number a token reads is protected
([ADR 0013](decisions/0013-structured-questions-and-lists.md)): counts in previews, snapshot
reports and diffs move by a little noise, the same way every time the same people are counted,
and distributions show only values that at least k people share. A count inside a report
that describes fewer than k people (`other`, `nulls`, invalid rows, a diff's `added`) is
`null`, the same as when it describes nobody. A rendition's rows and the
counts a Padhoc-run transport reports in a delivery's `result` (rows imported, contacts
created) show the snapshot's protected count; other numbers a platform returns are withheld.
People in the console see the exact numbers. The only exact counts you get back are the ones
you reported yourself with `confirm_delivery`.

`suppressed: true` means the result was below the workspace's k-anonymity threshold: a
snapshot's report then gives `rows.fewer_than` instead of the count and nothing else, and a
preview gives `estimated_rows_fewer_than`. The key column (for e-mail and phone keys) and PII
columns cannot be compared with a value you chose (`sensitive_filter`): filter on other columns
or on catalog segments; `IS NULL` and joins between datasets work. Pass `parent_id` when
refining an earlier snapshot so the approver sees "12,431 added, 3 removed" instead of a bare
number.
