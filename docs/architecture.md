# Architecture

Padhoc separates three things that usually get mixed up: **control** (the agent's reasoning),
**data transport** (the rows) and **provenance** (the proof). The model only ever touches
control. Data flows from the source database to object storage to the destination, either
directly or, when an agent carries the delivery, through the agent's sandbox under a
single-use grant ([ADR 0009](decisions/0009-agents-carry-deliveries.md)). Provenance is
written at every step.

```
┌──────────┐  MCP / REST   ┌──────────────────────────────┐          ┌──────────────┐
│  agent   │ ────────────► │  API  (FastAPI)              │ ───────► │  console     │
│ (Claude) │ ◄──────────── │  auth · catalog · validation │  cookies │  (React SPA) │
└──────────┘  report + id  │  snapshots · approvals       │          └──────────────┘
                           │  grants · notifications      │                 ▲ approve
                           └───────────┬──────────────────┘                 │
                                       │ outbox → Postgres job queue (procrastinate)
                           ┌───────────▼──────────────────┐
                           │  worker                      │
                           │  export · seal · deliver     │
                           │  notify · cleanup · erase    │
                           └──┬────────────┬──────────────┘
        read-only, REPEATABLE │            │ never overwrite
   ┌──────────────────────────▼──┐   ┌─────▼──────────────────────────────────┐
   │  source Postgres or Trino   │   │  object storage (S3 API)               │
   │  schema `padhoc.*` views    │   │  ws/{ws}/snapshots/{id}/manifest.json  │
   └─────────────────────────────┘   │                      signature.json    │
                                     │                      membership.bin    │
                                     │                      data/part-*.parquet
                                     └─────┬──────────────────────────────────┘
                                           │ presigned URLs via grant, or worker push
                                     ┌─────▼──────────────────────────────────┐
                                     │  destination: Brevo · Resend · S3 ·    │
                                     │  feed · consumer with a service token  │
                                     │  · agent sandbox (single-use grant)    │
                                     └────────────────────────────────────────┘
```

## Components

| Component | Package | Runs as |
| --- | --- | --- |
| API, MCP server, console hosting | `api/` (`padhoc_api`) | `padhoc-server serve` |
| Worker | `worker/` (`padhoc_worker`) | `padhoc-worker` |
| Shared core | `core/` (`padhoc_core`) | library |
| Spec primitives, SDK | `sdk/python/` (`padhoc`) | library + `padhoc` CLI |
| Console | `console/` | static files served by the API |

The API and the worker share one Postgres database (metadata, audit log, notifications, job
queue) and one bucket. They can scale independently; several workers can share the queue. A small
install runs the worker inside the API process and keeps the files in Postgres, so one container
and one database are the whole of it ([ADR 0014](decisions/0014-one-container-installs.md)).

## The lifecycle of a snapshot

1. **Request.** `create_snapshot(source, purpose, definition or query, ttl_days)` compiles a
   structured definition to SQL in the source's dialect (or takes agent SQL where the source
   allows it, [ADR 0013](decisions/0013-structured-questions-and-lists.md)), validates the SQL
   against the published catalog, counts the rows, assigns a per-workspace number, writes the
   row with status `queued`, records the audit event and queues an export job in the
   transactional outbox. The response is the public view: no rows, no URLs, no exact count.
2. **Export.** The worker opens a read-only `REPEATABLE READ` transaction on the source, runs
   the resolved query through a server-side cursor in chunks of 50,000 rows, normalizes and
   validates the key per row, drops duplicates (first row wins) and invalid keys, converts
   values to Arrow types, and writes Parquet parts to a temporary directory, uploading each as
   it completes.
3. **Seal.** The sorted HMAC digests become `membership.bin`. The manifest is built from the
   recorded facts (query, catalog version, counts, file hashes, retention), canonicalized,
   fingerprinted and signed with the workspace's Ed25519 key. Manifest and signature are
   uploaded last; the database row is updated to `sealed` with a copy of everything so lists
   and approvals never read storage.
4. **Report.** Distributions of low-cardinality columns, e-mail domains, five masked examples,
   warnings and, for a child, the diff with its parent via the two membership indexes. Below
   the k-anonymity threshold only counts survive. Sealing builds two reports: the exact one for
   people and an agent view whose every count is perturbed by cell key, which is all a token
   reads ([ADR 0013](decisions/0013-structured-questions-and-lists.md)).
5. **Delivery.** `deliver_snapshot` checks key-type compatibility and the destination's mapping
   (for Brevo also the remote attributes), then creates a delivery bound to the fingerprint and
   the destination. A destination with its own format first gets a rendition: the file in that
   format, sealed with its own fingerprint ([ADR 0009](decisions/0009-agents-carry-deliveries.md)).
   The approval request then meets the destination's approval rules, which decide on that one
   file ([ADR 0010](decisions/0010-approval-rules.md)), or waits for a person.
6. **Approval.** A logged-in owner, admin or approver sees the report, query, purpose, catalog
   version, source, destination, mapping, the agent's rationale and cited questions, and the
   parent diff, and approves or rejects, in the console or in a connected app whose server
   passes it on with an approval key ([ADR 0017](decisions/0017-approval-keys.md)). The decision
   is an audit event and reaches the workspace's channels. Approval starts the
   push job (Brevo, Resend, S3), puts the file in a feed in place of the one before
   ([ADR 0011](decisions/0011-living-lists-and-feeds.md)), or, for a pull or agent destination,
   makes grants possible.
7. **Transfer.** Pushes download the parts, verify hashes, convert and upload. Pulls issue
   short-lived presigned URLs plus the signed manifest to a service token bound to the
   destination; the consumer verifies and only then uses the data. Both are audit events, and
   the first transfer marks the delivery `delivered`: the data has left the system. An
   agent-carried delivery is redeemed once by the SDK in the agent's sandbox and becomes
   `delivered` when the agent confirms what the platform answered (`confirm_delivery`).
8. **Retention.** A scheduled job removes the data files after `expires_at`, expires pending
   approvals, and keeps manifest, signature and membership index.
9. **Erasure.** A deletion request computes the key's HMAC and searches every index. Active,
   undelivered snapshots get a derived child without that row (inheriting the approval; the
   parent is superseded). Delivered ones are logged; the destination handles its own
   suppression. Deleting a workspace destroys its keys ("crypto-shredding").

## Policies and where they live

| Policy | Enforced by |
| --- | --- |
| Which rows and columns exist at all | Views in the source database (read-only role) |
| Which datasets and columns an agent may use, for which purpose | Catalog (published version, with column roles) + the definition compiler + SQL validator |
| Which numbers an agent may read | Cell key perturbation and a minimum of k people per number (`disclosure.py`, [ADR 0013](decisions/0013-structured-questions-and-lists.md)) |
| Who counts as one person | A question: the dataset's `person_column` in the catalog, else the source's key; a row that names nobody counts as one only where the catalog names a `row_column`. A list: the source's key, and only people who have one ([ADR 0015](decisions/0015-questions-count-by-person-column.md)). A file of rows: one row per row of a dataset with a `row_column`; whose rows they are is recorded by the key, joined from the person dataset when the rows lack it, and only the listed columns leave ([ADR 0016](decisions/0016-files-of-rows.md)) |
| Whether agents may write SQL | Per source (`agent_sql`), off for new sources |
| Row limits, statement timeouts, default retention | Per source |
| TTL bounds, k-anonymity, rate limits, audit retention | Per workspace (settings) with installation defaults |
| Where data may go | Destinations: an allowlist of targets admins activate; agents may propose one (ADR 0009) |
| Who may approve, and when it is automatic | Roles; approval keys for connected apps, limited to destinations, sources, purposes and rows ([ADR 0017](decisions/0017-approval-keys.md)); per-destination approval rules that decide on one file ([ADR 0010](decisions/0010-approval-rules.md)) |
| What an agent token may touch | Token scopes: sources, purposes, destinations, grant redemption and a row cap per delivery |

## Multi-tenancy

Every table carries `workspace_id` except users and sessions (a user can be a member of several
workspaces). The application filters on it everywhere; storage is prefixed per workspace; keys
and secrets are per workspace, encrypted under one master key kept outside the database.
Row-level security and per-workspace limits are planned for the hosted version and do not
block self-hosting one workspace.

## Dependencies by design

Plain Postgres is the only hard dependency; files go to any S3 API, or to Postgres itself on a
small install. No Redis, no broker (the queue is Postgres via procrastinate with
`LISTEN/NOTIFY`), no external auth provider (passwords with argon2, sessions in Postgres, magic
links when e-mail is configured), no vendor-specific storage features (the never-overwrite rule
is enforced with conditional puts and a HEAD check, or an insert that never updates).
