# Storage layout and the grant exchange (v1.0)

## Objects

```
ws/{workspace_id}/snapshots/{snapshot_id}/manifest.json
ws/{workspace_id}/snapshots/{snapshot_id}/signature.json
ws/{workspace_id}/snapshots/{snapshot_id}/membership.bin
ws/{workspace_id}/snapshots/{snapshot_id}/data/part-NNNNN.parquet
ws/{workspace_id}/deliveries/{delivery_id}/…        transient files for pushes (e.g. a CSV for Brevo)
```

- Keys are never overwritten. Writers use conditional puts (`If-None-Match: *`) and a HEAD
  check so the rule holds on providers that ignore the header.
- Parquet parts use Zstandard compression and one row group per export chunk. Readers must
  concatenate parts in `manifest.files` order.
- After `retention.expires_at` the `data/` objects are deleted. The three proof objects stay
  for as long as the workspace keeps its audit log.

## Grants

A consumer never receives a permanent URL. With a **service token** bound to a destination
it calls

```
POST /api/v1/workspaces/{workspace_id}/snapshots/{snapshot_id}/grants
```

which succeeds only when a human (or an explicit auto-approval policy) approved delivery of
this snapshot to that destination. The response is

```json
{
  "grant_id": "…",
  "snapshot_id": "…",
  "fingerprint": "sha256:…",
  "expires_at": "2026-10-27T12:15:00+00:00",
  "manifest": { … },
  "signature": { … },
  "public_key": "<base64>",
  "files": [
    {"path": "data/part-00000.parquet", "url": "https://…presigned…"},
    {"path": "membership.bin", "url": "https://…presigned…"}
  ]
}
```

The consumer verifies the signature, downloads every file while hashing it, compares each hash
and size with the manifest, and uses nothing until everything matches. Every grant is an
audit event: snapshot, fingerprint, destination, token, expiry.
