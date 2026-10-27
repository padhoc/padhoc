# 0004 — A per-workspace HMAC membership index outlives the data

**Status:** accepted · **Date:** 2026-10-27

## Context

After the retention period the Parquet files are deleted, but two questions must remain
answerable: "was this address in snapshot 123?" (complaints, audits) and "in which snapshots
was this address?" (deletion requests). Storing the keys defeats retention; storing nothing
defeats accountability.

## Decision

Every snapshot carries `membership.bin`: the sorted, unique HMAC-SHA256 digests of every
normalized key, keyed with a per-workspace secret. It is referenced (path, hash, count) in the
signed manifest, kept as long as the audit log, and used for parent/child diffs and deletion
requests. Deleting a workspace destroys the secret.

## Consequences

- Lookups and diffs need no data files and no database rows.
- The index is pseudonymised personal data, not anonymised; its retention rests on
  accountability. Whether an entry may remain for someone who requested erasure is an open
  legal question recorded in the brief.
- Key normalization had to become part of the spec, since consumers must normalize identically
  to test membership.
