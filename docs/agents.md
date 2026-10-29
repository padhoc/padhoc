# Using Padhoc from an agent

Padhoc exposes ten MCP tools over streamable HTTP at `/mcp`, authenticated with an agent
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
| `describe_source(source)` | The catalog: datasets, columns (exportable / pii), segments, glossary, example queries. Never rows. |
| `get_dataset(source, dataset)` | Full detail of one dataset |
| `preview_query(source, query, purpose)` | Validates the SQL and runs a trial: row count, distributions, masked examples, warnings. Nothing is stored. Rejections explain what to fix. |
| `create_snapshot(source, query, purpose, ttl_days?, parent_id?, idempotency_key?)` | Materializes a sealed snapshot; returns `queued` |
| `get_snapshot(snapshot_id)` | Status, report, deliveries, diff with the parent |
| `list_snapshots(source?, status?, purpose?, limit?)` | Recent snapshots |
| `list_destinations()` | Activated destinations with accepted key types, transport (`padhoc`, `agent`, `feed`) and their approval rules |
| `deliver_snapshot(snapshot_id, destination, list_name, idempotency_key?)` | Requests delivery; renders the file when the destination has a format, then a rule or a person decides |
| `get_delivery(delivery_id)` | `rendering`, `pending_approval`, `approved`, `queued`, `delivering`, `delivered`, `rejected`, `failed`, `expired`, with the rule check |
| `request_delivery_grant(delivery_id)` | For approved deliveries to `agent` destinations: a single-use grant the SDK redeems in your sandbox |
| `confirm_delivery(delivery_id, outcome, …)` | Records the platform's answer after you carried a delivery |
| `propose_destination(…)` | Proposes a platform account; it does nothing until an admin activates it |
| `save_list(source, purpose, query, name, destination?)` | Saves a living list; saving again under the same name changes it |
| `list_lists()` / `get_list(list)` | Living lists; one list with its last refreshes, entered and left, and how each delivery was approved |
| `refresh_list(list)` | Seals the list's query again as a child of its last snapshot; delivers it when sealed if the list has a destination |

There is deliberately no tool to download data, to approve, to set approval rules, to activate
a destination or to read a feed's address. Those belong to service tokens, admins and
logged-in humans.

### Keeping a list current

Save the definition once with `save_list`, then call `refresh_list` whenever your own schedule
says so: Padhoc keeps none. Each refresh is a sealed child snapshot; if the list names a
destination, the delivery is requested as soon as it is sealed. Read the destination's rules in
`list_destinations`: with `max_change`, the first delivery of a list waits for a person, and
later refreshes pass by rule while they stay within that fraction of what the person approved.
A refresh that moved too far, or a new list name, goes to a person again
([ADR 0010](decisions/0010-approval-rules.md), [ADR 0011](decisions/0011-living-lists-and-feeds.md)).

[ADR 0009](decisions/0009-agents-carry-deliveries.md) (accepted, not built yet) lets agents
carry deliveries themselves: after a human approves a rendition, `get_delivery` returns a
single-use grant that the Padhoc SDK redeems in the agent's sandbox, the agent's code calls the
platform's API, and `confirm_delivery` records the platform's answer. Agents will also be able
to propose a destination, which does nothing until an admin activates it. Approving stays with
humans.

## Writing queries

- One `SELECT`; CTEs and subqueries are fine, `UNION` is not (yet).
- Only datasets from the catalog that are released for the purpose; no schema prefix needed.
- The key column must be in the output; only exportable columns may be selected (others may be
  used in `WHERE`).
- `{{segment:slug}}` expands to the catalog's definition. `:asof`, `now()`, `CURRENT_DATE` all
  become one recorded timestamp so the query can be replayed.
- `random()`, `gen_random_uuid()` and friends are rejected; `LIMIT` without `ORDER BY` gets a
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
  "suppressed": false
}
```

`suppressed: true` means the result was below the workspace's k-anonymity threshold: you get
the count and nothing else, and a preview gives `estimated_rows_fewer_than` instead of the
count. The key column (for e-mail and phone keys) and PII columns cannot be compared with a
value you chose (`sensitive_filter`): filter on other columns or on catalog segments; `IS NULL`
and joins between datasets work. Pass `parent_id` when refining an earlier snapshot so the approver
sees "12,431 added, 3 removed" instead of a bare number.
