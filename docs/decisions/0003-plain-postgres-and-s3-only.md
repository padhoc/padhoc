# 0003 — Plain Postgres and an S3 API are the only hard dependencies

**Status:** accepted · **Date:** 2026-10-27

## Context

Sealpod must be self-hostable in fifteen minutes and run as a hosted service on DigitalOcean.
Every extra moving part (Redis, a broker, an auth provider, vendor-specific storage features)
raises the bar for both.

## Decision

- Metadata, audit log, notifications and the job queue live in Postgres (procrastinate with
  `LISTEN/NOTIFY`). No Redis, no broker.
- Snapshot files live behind the S3 API (boto3 with `when_required` checksums); any provider
  works; never-overwrite is enforced by Sealpod with conditional puts and a HEAD check.
- Login is passwords (argon2) with sessions in Postgres and magic links when e-mail exists; no
  external identity provider in the core. OIDC may come later.
- No platform-specific features (Supabase Auth, PostgREST, RLS as the only guard): the API is
  the only way to the data because that is where tokens, purposes and approvals are enforced.

## Consequences

- One image, two processes, two backing services. Compose works on a laptop; App Platform
  works with managed Postgres and Spaces.
- Transaction-mode poolers are unsupported for the job queue; use direct connections or
  session mode.
- Row-level security is a planned second safety net for the hosted version, not a replacement
  for application filtering.
