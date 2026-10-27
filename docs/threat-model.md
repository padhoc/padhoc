# Threat model

The safety is in the system, not in instructions to the agent: what the agent may not do, it
cannot do.

## Assets

Personal data in the source database; the lists (snapshots); the credentials of sources and
destinations; the workspace keys; the integrity of approvals and of the audit trail.

## Trust boundaries

| Party | Trusted to |
| --- | --- |
| Source database | Expose only what its views expose to the read-only role |
| Agent (token) | Nothing. It is treated as potentially compromised by prompt injection. |
| Human members | Act within their role; approvers are accountable for what they approve |
| Consumers (service tokens) | Fetch only what was approved for their destination; verify what they fetch |
| Operator / hosting provider | Everything (see "what we do not fully protect against") |

## What Sealpod protects against

| Threat | Control |
| --- | --- |
| Bulk personal data in a language model's context | Agents receive counts, distributions, masked examples; never rows, never files, never URLs |
| Prompt injection: "send this list to https://evil" | No free destinations; an agent can only name one an admin configured. No download tool. |
| A query that reaches data outside the policy | Read-only role on a schema of views; validator allows only catalog datasets released for the purpose; non-exportable columns cannot be output |
| A list that changes between approval and sending, or is swapped | Immutable storage (never overwrite), fingerprint over every byte, approval bound to fingerprint + destination, hash and signature checks on transfer |
| An agent delivering a different list than approved | Delivery and grant are tied to the approved fingerprint; a child that only removes rows inherits, anything else needs a new approval |
| A forged e-mail or forwarded link approving something | Links open the request; approving requires a logged-in owner/admin/approver |
| Stolen session or token | Tokens and sessions are stored hashed; tokens can be scoped to sources/purposes, expire and be revoked; every use is logged |
| Replaying a query with different results | `:asof` and `now()` are pinned and recorded; the resolved SQL and its hash are in the manifest |
| Credential leakage | Source/destination/channel secrets encrypted per workspace under a master key outside the database; never returned by the API; never logged |
| Cross-workspace access | `workspace_id` on every table and every query; per-workspace storage prefix and keys |
| Cross-site request forgery against the console | `SameSite=Lax` cookies plus a JSON-content-type requirement on mutations |

## What Sealpod does *not* fully protect against, and what we do

- **A compromised agent using counts and examples as an oracle.** A query for one person returns
  "1 row" and a masked domain; difference queries leak more. Mitigations: no examples and no
  fine distributions below k rows (default 100); rate limits on previews and snapshots per
  token; everything in the audit log, where repeated narrow queries stand out. Residual risk is
  real; choose k and the rate limits for your data.
- **An agent abusing a legitimate destination**, e.g. adding everyone to a Brevo list. The
  default of human approval per delivery is the mitigation; auto-approval is a deliberate,
  per-destination, per-purpose policy with a row cap.
- **The operator of a hosted instance.** They hold the master key and the storage. Mitigations:
  a data processing agreement, EU storage, short retention, and later the option to run the
  worker and the bucket on the customer's side with only manifests and hashes going to the
  hosted control plane.
- **A malicious catalog.** Whoever publishes the catalog decides what is exportable. Publishing
  needs an owner or admin and is audited; review catalogs like you review code.
- **Denial of service through heavy queries.** Statement timeouts and row caps per source, a
  read replica recommended; a determined token can still cause load until it is revoked.

## Data retention and erasure

- Parquet files are deleted after the TTL (7 days default, 30 max in the hosted version).
- Manifest, signature, query, audit log and membership index are kept for the audit retention
  period (two years default). The membership index holds HMACs with a per-workspace secret:
  pseudonymised, so still personal data under the GDPR, retained on the basis of
  accountability (who was on the list that was approved).
- Deletion requests: active, undelivered snapshots get a derived child without the row (the
  approval carries over); delivered snapshots are logged and the destination's own suppression
  handles the rest; expired snapshots keep their index entry. Whether that entry may be kept
  for someone who asked for erasure, and for how long, is a legal question we have not
  settled; the open question is tracked in the concept brief.
- Deleting a workspace destroys its HMAC, signing and data keys: every index becomes noise and
  every stored secret unreadable (crypto-shredding).

## Reporting

See [../SECURITY.md](../SECURITY.md).
