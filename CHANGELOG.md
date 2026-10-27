# Changelog

All notable changes to Padhoc are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow semantic versioning.
The snapshot spec has its own version (see `spec/versioning.md`).

## [Unreleased]

### Changed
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
