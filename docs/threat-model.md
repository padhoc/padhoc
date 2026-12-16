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
| Agent runtime (sandbox) | Redeem a delivery grant for an approved rendition and pass its bytes to the named platform. Padhoc cannot see or limit what happens there after redemption ([ADR 0009](decisions/0009-agents-carry-deliveries.md)). |
| Human members | Act within their role; approvers are accountable for what they approve |
| A connected app's server (approval key) | Show a request to the right person and pass on what that person decided, within the key's limits. Padhoc takes its word for who decided ([ADR 0017](decisions/0017-approval-keys.md)). |
| Consumers (service tokens) | Fetch only what was approved for their destination; verify what they fetch |
| Operator / hosting provider | Everything (see "what we do not fully protect against") |

## What Padhoc protects against

| Threat | Control |
| --- | --- |
| Bulk personal data in a language model's context | Tool results are protected counts and totals (each describes at least k people and is perturbed), distributions, masked examples and identifiers; never rows, never URLs. An agent-carried delivery reaches the agent's sandbox through the SDK, which returns counts to the model. |
| Prompt injection: "send this list to https://evil" | No free destinations; an agent can only name a target an admin activated, and a proposed destination does nothing until then. Grants are bound to one rendition and one destination. No download tool. |
| A delivery grant leaking or being reused | Issued only after approval, single use, valid for minutes, bound to one rendition and destination; every redemption is logged and compared with the agent's `confirm_delivery` |
| A download link leaking or being altered | Links are presigned by the bucket or, with files in Postgres, signed by the API with a key derived from the master key over the file key, the expiry and the file name; they expire and name one file, and the access log leaves out query strings and feed secrets ([ADR 0014](decisions/0014-one-container-installs.md)) |
| A query that reaches data outside the policy | Read-only role on a schema of views; validator allows only catalog datasets released for the purpose; non-exportable columns cannot be output |
| An agent using counts to learn about one person (`WHERE email = '…' AND internal_score > 0.7`) | The key column (e-mail, phone) and PII columns may not be compared with values the agent chose: no `=`, `LIKE`, `IN (…)`, `CASE` or `NULLIF` on them, only `IS NULL` on the column itself and joins between datasets; a column named like a sensitive one must be that column as it is (case, spaces and type aside); `VALUES` lists and column alias lists (`WITH c(x) AS …`), which rename columns by position, are rejected. Examples show the first character of the key and of PII columns, and nothing of a column computed from PII under a name of its own, so slicing a value into one-character columns spells out nothing. A preview below k rows says only that the list is smaller than k. Admin-written segments may still filter on PII. |
| An agent subtracting two answers to learn about one person (count of NL, minus NL without the one fan in Zeist with 37 events and a high score) | Agents send structured definitions; Padhoc writes the SQL and knows what every number is. Every count and total the agent sees is perturbed by the cell key method: the noise depends on exactly who is counted, so asking again changes nothing and two answers that differ by one person differ by noise. Cells with fewer than k people are withheld, and so are cells that the noise takes below k, so the step from k-1 to k people does not show for certain; totals are capped per person, withheld when two people make up most of them, and move by up to the largest contribution; there is no min or max. Agent SQL is off for new sources ([ADR 0013](decisions/0013-structured-questions-and-lists.md)). |
| Counts about people who have no key, and so nothing to perturb a count with | A question gives everyone a record key, from the person column the catalog names for the dataset when they have no key, and leaves out rows that have neither. A list leaves rows without a key out of its SQL, so no preview or report counts them ([ADR 0015](decisions/0015-questions-count-by-person-column.md)). |
| Rows that name no person (order lines without an address) counted as if each were a person, so one unnamed buyer with k lines passes the threshold | Off unless whoever publishes the catalog names a `row_column` for the dataset; the console shows it on the dataset. A named person is always counted as one, the rows stay perturbed and capped, and no row reaches the agent. Residual: for those rows the threshold counts rows. Use the coarsest id one buyer's rows share ([ADR 0015](decisions/0015-questions-count-by-person-column.md)). |
| A file of rows (order lines) read back per person: a row count perturbed by ±2 tells how many rows one person has; the key leaving with a file for a partner that does not need it | Counts of a file of rows are perturbed per person: people as a count, rows as a total that moves by up to the largest contribution and is withheld when two people dominate; agents get no distributions of it. The key and the row column stay in the sealed snapshot; only a rendition of the listed columns leaves, so pull destinations, which hand out the sealed Parquet, refuse such files. Rows of people without a key are left out so every person in a file is in its index and can be erased. Residual: other columns of a row (a street, a rare product, a time) can still single a person out; the catalog's `exportable` flags and the approver decide ([ADR 0016](decisions/0016-files-of-rows.md)). |
| A query function that reaches outside the data | Agent SQL may only call functions on an allow-list; the compiler emits only those |
| A list that changes between approval and sending, or is swapped | Immutable storage (never overwrite), fingerprint over every byte, approval bound to fingerprint + destination, hash and signature checks on transfer |
| An agent delivering a different list than approved | Delivery and grant are tied to the approved fingerprint; a child that only removes rows inherits, anything else needs a new approval |
| A forged e-mail or forwarded link approving something | Links open the request; approving requires a logged-in owner/admin/approver, or an app's approval key, which is in no link |
| An agent approving what it asked for | Agent, service and admin tokens cannot decide and no tool does it; an approval key cannot ask for, seal or carry anything; only a logged-in owner or admin creates one, so an admin token cannot make its own ([ADR 0017](decisions/0017-approval-keys.md)) |
| Stolen session or token | Tokens and sessions are stored hashed; tokens can be scoped to sources/purposes, expire and be revoked; every use is logged |
| Replaying a query with different results | `:asof` and `now()` are pinned and recorded; the resolved SQL and its hash are in the manifest |
| Credential leakage | Source/destination/channel secrets encrypted per workspace under a master key outside the database; never returned by the API; never logged. Platform credentials for agent-carried transports stay in the agent's runtime and never pass through Padhoc. |
| Cross-workspace access | `workspace_id` on every table and every query; per-workspace storage prefix and keys |
| Cross-site request forgery against the console | `SameSite=Lax` cookies plus a JSON-content-type requirement on mutations; a cookie POST needs it even without a body, so a same-site page (a sibling subdomain, another localhost port) cannot send a bodiless `fetch` or `sendBeacon` |

## What Padhoc does *not* fully protect against, and what we do

- **A compromised agent using counts and examples as an oracle.** The agent can no longer point
  a query at a known address, and subtracting two answers yields noise rather than one person
  (see above). Consistent noise is not a formal differential-privacy guarantee: an agent that
  averages many *different* trackers around the same person can still chip away at it, and a
  set of people that is withheld stays withheld when asked again, so a set near k that turns
  visible when one person is added says that person matched; the noisy threshold makes that
  one-sided and costs the agent tries, it does not rule it out.
  Mitigations: no examples and no distributions below k rows (default 100), cells below k
  withheld; rate limits on previews, questions and snapshots per token; everything in the audit
  log, where repeated narrow questions stand out. A sealed snapshot is exact for people, because
  the approver needs the exact file, and perturbed for agents: tokens only ever read its agent
  view, whose counts, distributions and differences are protected like a preview's (a rendition's
  row count and rule facts included); a snapshot costs a rate-limited, audited request. After
  approval, a transport Padhoc runs reports exact counts (rows imported, contacts created): a
  token reads the snapshot's perturbed count in their place and no other number the platform
  returned, while people read them exact. The only place an exact count of a list still reaches
  an agent is an agent-carried delivery: the approved file itself lands in the agent's sandbox
  by design ([ADR 0009](decisions/0009-agents-carry-deliveries.md)), and the counts the agent
  reports with `confirm_delivery` (`result.confirmation.counts`) are its own account of that
  file, shown unchanged to any token that reads the delivery. Residual risk is real; choose k
  and the rate limits for your data. A privacy budget per token can follow if a deployment
  needs one.
- **An agent abusing a legitimate destination**, e.g. adding everyone to a Brevo list. The
  default of human approval per delivery is the mitigation. Approval rules are set by owners
  and admins per destination, decide on one sealed file, never approve a list below k rows by
  default, and with `max_change` measure against the last delivery a person approved, so
  automatic refreshes cannot drift; `max_per_day` caps how many files a rule lets through, and a
  daily digest names them.
- **A compromised app server.** Whoever holds an approval key can approve any request within its
  limits, in anyone's name, and read exact counts and masked examples of those requests. It cannot
  choose the data, the destination or the format, and cannot fetch the file with it. Mitigations:
  limit the key to the app's own destinations and a number of rows, keep it on a server where no
  agent can read it, revoke it in the console; the audit log names the key and, apart from it, the
  person the app named.
- **An agent in a signed-in browser.** An agent that drives a browser in which a person is signed
  in to Padhoc, or to a connected app, can press Approve as that person. Let such agents work in a
  browser profile of their own.
- **A compromised agent sandbox.** An agent-carried delivery hands the approved rendition to
  code in the agent's runtime; after redemption, Padhoc does not see where the bytes go.
  Mitigations: a human approves the exact rendition and destination first; the grant works
  once and for minutes; ad-platform renditions contain only SHA-256 hashes; tokens can be
  denied grant redemption; redemptions without a matching `confirm_delivery` stand out in the
  audit log. Run agent sandboxes with network egress limited to the platform's API. Residual
  risk: whoever controls the sandbox at redemption time controls that one file.
- **An agent misreporting a delivery.** `confirm_delivery` records what the agent says the
  platform answered. Where the platform offers a read API (for example an audience's
  approximate size), Padhoc checks it; elsewhere the record is the agent's word.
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
