# Changelog

All notable changes to Padhoc are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow semantic versioning.
The snapshot spec has its own version (see `spec/versioning.md`).

## [Unreleased]

### Added
- Approve deliveries in your own app (ADR 0017). An approval key (`ph_approval_…`, Tokens, Create
  token) lets a product's server read what waits and pass on what its people decided, with the
  person's name and the fingerprint they were shown. People who approve there need no account in
  Padhoc. The key does nothing else, can be limited to destinations, sources, purposes and a number
  of rows, and only a logged-in owner or admin creates one. The approval and the audit log say who
  decided according to which app. Guide: `docs/approve-in-your-app.md`.
- A delivery that waits for a person has a `review_url`, in `deliver_snapshot`, `get_delivery` and
  the REST API: the page where they decide, for the agent to pass on. A sign-in link asked for from
  that page now returns to it, also in another tab or on a phone, where the decision comes first.
- Slack and webhook channels hear of a decision (`approval_decided`). A channel that gets every
  event gets this one too.
- The console handles destinations an agent carries (ADR 0009). "Add destination" offers
  "Carried by an agent" (platform, account, file format, notes). A destination an agent proposed
  shows as proposed in the list and on its page, with Activate and Decline for owners and
  admins; until then it has no Enable switch, since enabling it alone delivers nothing. Creating
  an agent token can limit it to destinations, allow it to carry approved files itself, and cap
  the rows per delivery; the token list shows those scopes. All of it was in the API already.
- Create a workspace from the console: "New workspace" in the workspace switcher asks for a
  name and opens the new workspace, with you as its owner. A workspace created without a slug
  gets a free one (`marketing`, `marketing-2`, …) instead of an error when the name is taken;
  a slug you ask for is still refused when another workspace has it.
- Questions count everyone, not only people with a key (ADR 0015). A dataset in the catalog
  may name a `person_column`, such as a customer id; `analyze` then counts people by it, so
  people without an e-mail address are in the totals, and a view without contact details can
  answer questions. `describe_source` reports `counts_people_by` per dataset and an answer says
  `counted_by`. Lists still leave with the source's key.
- Questions about order lines are complete (ADR 0015). A dataset with many rows per person may
  name a `row_column` in the catalog, such as a line id: a row that names no person then
  counts as one person instead of being left out, `<dataset>:count` counts the dataset's own
  rows, and a dataset that names no person at all can be asked about. Off by default: for
  those rows the threshold counts rows, not people.
- One-container installs (ADR 0014). `PADHOC_STORAGE=postgres` keeps files in the database,
  inserted once and never updated, with download links signed by the API (`/api/v1/files/…`);
  `padhoc-server copy-files` moves them to a bucket later. `padhoc-server serve --with-worker`
  (`PADHOC_RUN_WORKER`) runs the job worker in the API process and restarts it after an error.
- Deploy to DigitalOcean: a button template (`.do/deploy.template.yaml`) that creates one web
  component and a dev database and asks only for the master key, `deploy/digitalocean/deploy.sh`
  for doing the same with `doctl` from a fork, and `app.production.yaml` for a managed database,
  Spaces and a separate worker. A test keeps the specs in step with each other and the CLI.
- Deploy to Cloudflare (`deploy/cloudflare/`): a Worker in front of one container, a cron
  trigger that keeps it running, restarts after a deploy or a settings change, and the public
  address learned from the first visit.
- `PADHOC_CLIENT_IP_HEADER` records the client's address from the platform edge's header
  (`do-connecting-ip`, `cf-connecting-ip`); `PADHOC_S3_CREATE_BUCKET` creates a missing bucket
  in production; `padhoc-server serve` listens on `$PORT` when set.
- CI runs the compose smoke test in the one-container shape too, and type-checks the Worker.
- Structured questions and lists (ADR 0013). `analyze` answers totals per group (people, row
  counts, sums and averages by columns, time grains, numeric buckets and segments); every
  number describes at least k people and moves by consistent noise (cell key method), totals
  are capped per person and withheld when two people dominate. Lists take a `definition` with
  the same conditions (`has`/`has_no` on related data, `any`, `not`, `within`), output columns,
  totals from related data, ordering and a `holdout` that keeps the same people off every
  refresh. Padhoc writes the SQL, which still passes the validator. The catalog gains column
  roles (`filter`, `group_by`, `measures`, `cap`, `buckets`) and `time_column`.
- `propose_segment`: an agent proposes a SQL condition; an admin adds it to a catalog draft
  from the template page and publishes it.
- Delivery requests carry a `rationale` and the questions behind the list; the approval page
  shows both.
- An Open Audience Protocol template (`examples/oap`): canonical OAP tables, a model and policy
  views with consent per purpose and channel that run unchanged on PostgreSQL and Trino, and a
  catalog with segments in OAP's vocabulary. Tests check that both engines count the same
  people for every example query.
- Trino sources for lakehouses (ADR 0012): Iceberg, Delta or Hive tables behind governed views,
  a read-only check that asks Trino without writing, Trino SQL in the validator, one statement
  per export, and a Compose file with a Trino for trying and testing it.
- Living lists (ADR 0011): `save_list`, `list_lists`, `get_list` and `refresh_list`. A refresh
  seals the stored query as a child of the list's last snapshot and, when the list names a
  destination, requests the delivery once sealed with the refresher's scopes.
- Feed destinations (ADR 0011): a stable address per list name that serves the latest approved
  CSV, with a secret shown once, an audit entry per fetch and the fingerprint as ETag.
- Approval rules that decide on one sealed file (ADR 0010): `min_rows` (defaults to the
  k-threshold), `columns`, `max_change` against the last delivery a person approved,
  `max_per_day`, ids and versions, the facts or failed conditions on every approval, and a
  daily digest of rule approvals.

### Security
- The console uses React Router 7. Version 6 has no release without the slow route matching
  on crafted paths (GHSA-x8j4-g9rr-8j87) and three smaller advisories, and the dependency
  audit failed on it.
- A list holds only people with a key. Rows without one are left out of a list's SQL instead
  of being read and dropped, so no preview or report counts people who have no record key to
  perturb the count with (ADR 0015).
- The key column (e-mail, phone) and PII columns can no longer be compared with values the
  agent chose, so a count cannot answer a question about one person; columns computed from PII
  are masked; `VALUES` lists are rejected; previews below the k-threshold give a bound, not a
  count.
- Tokens never read a URL in a delivery, a rendition or a delivery grant: platform payloads,
  error texts and comments have every URL withheld. A presigned URL a platform echoes back, in
  its answer or an error, is no longer stored.
- The access log no longer shows query strings or feed secrets, so a signed link or a login
  token in a request line is no longer written to the logs.
- Padhoc refuses to start without a valid `PADHOC_MASTER_KEY`, instead of failing at the first
  signup.

### Changed
- In a question, rows with an empty key (NULL or an empty text) are left out instead of
  counted together as one person, and the answer warns that rows without a key are not in the
  numbers unless the catalog names a person or row column or marks the key as not nullable.
- A question about a dataset with many rows per person returns the sum of a person's rows. It
  returned the largest row per person, so totals of orders asked directly were far too low.
- Reports no longer count rows with an empty key as invalid: a list does not read them.
- Agent SQL is a per-source switch (`agent_sql`), off for new sources and on for sources that
  existed. Agent SQL may only call functions on an allow-list, and a CTE may read an earlier one.
- Preview counts and distributions are perturbed like answers to questions; a sealed snapshot
  is exact for people in the console and perturbed for tokens (its `agent_view`), diff
  included. An empty preview or question looks like one with fewer than k people.
- After approval, the counts a Padhoc-run transport reports in a delivery's `result` (rows
  imported, contacts created) and Padhoc's count of a carried file (`rows_sent`) show tokens
  the snapshot's perturbed count; other numbers a platform returns are withheld from tokens.
  The counts an agent reports with `confirm_delivery` come back as it sent them.
- A timestamp with an offset in a definition is compared as that instant, in UTC, instead of
  losing its offset.
- Renamed the project from Sealpod to Padhoc. Packages are now `padhoc` (SDK), `padhoc-core`,
  `padhoc-api` and `padhoc-worker`, the commands `padhoc-server` and `padhoc-worker`, the npm
  package `@padhoc/sdk`, and every environment variable starts with `PADHOC_`. Manifests carry
  `padhoc_manifest_version` and signatures `padhoc_signature_version`; webhooks are signed in
  `X-Padhoc-Signature`. New API tokens start with `ph_`; `sp_` tokens issued earlier keep working.
  New source templates default to a views schema named `padhoc`.
- Console redesign: monochrome light and dark themes, workspace settings behind one Settings
  entry that slides the menu, and transitions throughout.

### Added
- Workspaces with per-workspace keys (HMAC, Ed25519, data-encryption key) encrypted under one
  master key; owners, admins, approvers and viewers; agent, service and admin tokens with
  source and purpose scopes; password login, magic links, one-time setup link.
- Source templates with a versioned catalog (datasets, columns, segments, glossary, example
  queries), drafts introspected from the database, publication; PostgreSQL adapter with
  read-only connections, statement timeouts and server-side cursors.
- SQL validation with sqlglot: single SELECT, catalog datasets per purpose, exportable columns,
  key column, no non-deterministic functions, `:asof`, `{{segment:…}}` macros, row limit.
- `preview_query` with counts, distributions, masked examples, k-anonymity and rate limits.
- Snapshots: REPEATABLE READ export, key normalization and dedupe, Parquet parts, membership
  index, signed manifest, fingerprint, reports with parent diff; derived child snapshots.
- MCP server with ten tools (streamable HTTP, bearer tokens) and the same functions over REST
  with idempotency keys and machine-readable error codes.
- Destinations: Brevo (file import with a new list per snapshot), Resend (audience contacts),
  S3-compatible bucket, pull via grant; approvals bound to fingerprint and destination;
  per-destination auto-approval by purpose with a row cap; grants with presigned URLs.
- Notifications: inbox, per-user e-mail preferences (SMTP or Resend API), Slack and signed
  webhooks per workspace.
- Retention: scheduled cleanup removes data files and keeps manifest, signature and index;
  deletion requests search every membership index and derive children for active snapshots.
- Console (Vite + React + Tailwind + shadcn/ui) served by the API.
- Python SDK (`padhoc`) and TypeScript SDK (`@padhoc/sdk`) with offline verification, grant
  fetching and shared spec fixtures; `padhoc verify` CLI.
- Docker image, Compose quickstart with a demo database, DigitalOcean App Platform spec, CI
  with lint, types, tests against Postgres and S3, image build, compose smoke test, zizmor,
  pip-audit, npm audit, trivy; signed releases.

## [0.1.0] — unreleased

First tagged release will be cut from the above.
