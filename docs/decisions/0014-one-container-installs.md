# 0014 — Small installs run one container and may keep files in Postgres

**Status:** accepted · **Date:** 2026-11-15 · amends [0003](0003-plain-postgres-and-s3-only.md)

## Context

ADR 0003 promised a self-hosted Padhoc in fifteen minutes with two backing services: Postgres
and an S3-compatible bucket, plus two processes. On a laptop Compose provides all of it. On a
platform that deploys from a button it does not: DigitalOcean's "Deploy to DigitalOcean" button
can create a container and a dev Postgres database but no Spaces bucket or access key, and
Cloudflare can create an R2 bucket but not the S3 credentials Padhoc needs to sign links. A
second process is a second billed component on App Platform and a second container on
Cloudflare, where keeping a container running is work in itself. Every one of those is a manual
step between "deploy" and a working install, and most first installs hold a few small lists.

## Decision

- **Files may live in the metadata database** (`PADHOC_STORAGE=postgres`). A `stored_files`
  table keeps each file under the same key a bucket would; a key is inserted once and never
  updated, so the never-overwrite rule holds. Where S3 hands out a presigned URL, the API serves
  `/api/v1/files/<key>?expires=…&signature=…`: an HMAC over the key, the expiry and the file name,
  with a key derived from the master key, checked in constant time. Downloads stream in 1 MB
  slices. `padhoc-server copy-files --from postgres --to s3` moves an install to a bucket.
- **The job worker may run inside the API process** (`PADHOC_RUN_WORKER=true` or
  `padhoc-server serve --with-worker`). It runs the same tasks on the same queues and is
  restarted with a back-off when it stops on an error.
- **A bucket stays the default and the recommendation** once lists are large or many: files in
  Postgres make the database and its backups grow with every snapshot until retention removes
  the data, and every download goes through the API.
- The access log never shows a query string or a feed secret, since a signed link in a log line
  is a working credential until it expires.

## Consequences

- The DigitalOcean button needs one value, the master key. The Cloudflare deploy needs two
  secrets, a Postgres URL and the master key.
- The hard dependencies are Postgres and a master key; an S3 API is the default for files but no
  longer required.
- One process shares one event loop: a large export runs in threads and slows requests a little,
  which a separate worker avoids. `deploy/digitalocean/app.production.yaml` is the larger shape.
- Download links point at the API, so `PADHOC_BASE_URL` must be the address the outside world
  uses. Deploy files set it from the platform or learn it from the first visit.
- CI runs the smoke test in both shapes: Compose with a bucket and a separate worker, and one
  container with files in Postgres.
