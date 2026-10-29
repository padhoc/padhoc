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
| `list_destinations()` | Configured destinations with accepted key types and whether a human must approve |
| `deliver_snapshot(snapshot_id, destination, list_name, idempotency_key?)` | Requests delivery; creates an approval request |
| `get_delivery(delivery_id)` | `pending_approval`, `approved`, `queued`, `delivering`, `delivered`, `rejected`, `failed`, `expired` |

There is deliberately no tool to download data, to request a grant, to add a destination or
to approve. Those happen with service tokens, admin tokens and logged-in humans.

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
