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
   │  source Postgres            │   │  object storage (S3 API)               │
   │  schema `padhoc.*` views   │   │  ws/{ws}/snapshots/{id}/manifest.json  │
   └─────────────────────────────┘   │                      signature.json    │
                                     │                      membership.bin    │
                                     │                      data/part-*.parquet
                                     └─────┬──────────────────────────────────┘
                                           │ presigned URLs via grant, or worker push
                                     ┌─────▼──────────────────────────────────┐
                                     │  destination: Brevo · Resend · S3 ·    │
                                     │  consumer with a service token         │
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
queue) and one bucket. They can scale independently; several workers can share the queue.

## The lifecycle of a snapshot

1. **Request.** `create_snapshot(source, query, purpose, ttl_days)` validates the SQL against
   the published catalog, counts the rows, assigns a per-workspace number, writes the row with
   status `queued`, records the audit event and queues an export job in the transactional
   outbox. The response is the public view: no rows, no URLs.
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
   the k-anonymity threshold only counts survive.
5. **Delivery.** `deliver_snapshot` checks key-type compatibility and the destination's mapping
   (for Brevo also the remote attributes), then creates a delivery plus an approval request,
   bound to the fingerprint and the destination. Auto-approval applies only when a policy for
   that destination and purpose exists and the row count fits.
6. **Approval.** A logged-in owner, admin or approver sees the report, query, purpose, catalog
   version, source, destination, mapping and parent diff, and approves or rejects. The
   decision is an audit event. Approval starts the push job (Brevo, Resend, S3) or, for a pull
   destination, simply makes grants possible.
7. **Transfer.** Pushes download the parts, verify hashes, convert and upload. Pulls issue
   short-lived presigned URLs plus the signed manifest to a service token bound to the
   destination; the consumer verifies and only then uses the data. Both are audit events, and
   the first transfer marks the delivery `delivered`: the data has left the system.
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
| Which datasets and columns an agent may use, for which purpose | Catalog (published version) + SQL validator |
| Row limits, statement timeouts, default retention | Per source |
| TTL bounds, k-anonymity, rate limits, audit retention | Per workspace (settings) with installation defaults |
| Where data may go | Destinations: an allowlist of targets admins activate; agents may propose one (ADR 0009) |
| Who may approve, and when it is automatic | Roles; per-destination approval rules that decide on one file ([ADR 0010](decisions/0010-approval-rules.md)) |
| What an agent token may touch | Token scopes: sources, purposes; with ADR 0009 also destinations, grant redemption and a row cap per delivery |

## Multi-tenancy

Every table carries `workspace_id` except users and sessions (a user can be a member of several
workspaces). The application filters on it everywhere; storage is prefixed per workspace; keys
and secrets are per workspace, encrypted under one master key kept outside the database.
Row-level security and per-workspace limits are planned for the hosted version and do not
block self-hosting one workspace.

## Dependencies by design

Plain Postgres and an S3 API are the only hard dependencies. No Redis, no broker (the queue is
Postgres via procrastinate with `LISTEN/NOTIFY`), no external auth provider (passwords with
argon2, sessions in Postgres, magic links when e-mail is configured), no vendor-specific
storage features (the never-overwrite rule is enforced with conditional puts and a HEAD check).
