# Changelog

All notable changes to Sealpod are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow semantic versioning.
The snapshot spec has its own version (see `spec/versioning.md`).

## [Unreleased]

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
- Python SDK (`sealpod`) and TypeScript SDK (`@sealpod/sdk`) with offline verification, grant
  fetching and shared spec fixtures; `sealpod verify` CLI.
- Docker image, Compose quickstart with a demo database, DigitalOcean App Platform spec, CI
  with lint, types, tests against Postgres and S3, image build, compose smoke test, zizmor,
  pip-audit, npm audit, trivy; signed releases.

## [0.1.0] — unreleased

First tagged release will be cut from the above.
