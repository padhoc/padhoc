# Sealpod snapshot specification

**Version 1.0 · Apache-2.0**

A Sealpod snapshot is a frozen list plus the proof of where it came from. This directory is
the normative description of the files a snapshot consists of, so that any system can store,
transfer and verify one without trusting the Sealpod API, or even running Sealpod.

| Document | What it defines |
| --- | --- |
| [manifest.md](manifest.md) | The manifest: fields, canonical form, fingerprint |
| [manifest.schema.json](manifest.schema.json) | JSON Schema of the manifest |
| [signature.md](signature.md) | Ed25519 signature document and verification procedure |
| [membership-index.md](membership-index.md) | The HMAC membership index |
| [keys.md](keys.md) | Key types: normalization and validation rules |
| [layout.md](layout.md) | Object layout in storage and the grant exchange |
| [versioning.md](versioning.md) | How the spec evolves, independent of the code |
| [fixtures/](fixtures/) | Test vectors every implementation must pass |

## A snapshot in one picture

```
ws/{workspace_id}/snapshots/{snapshot_id}/
├── manifest.json        what, when, from where, how many — signed
├── signature.json       Ed25519 signature over the canonical manifest, plus the fingerprint
├── membership.bin       sorted HMAC-SHA256 digests of every normalized key (no readable PII)
└── data/
    ├── part-00000.parquet   only allow-listed columns
    └── part-00001.parquet
```

The **fingerprint** is `sha256:` + the SHA-256 of the manifest's canonical bytes. The manifest
lists the SHA-256 of every data file and of the membership index, so the fingerprint commits
to every byte of the snapshot. A human approval in Sealpod binds to the fingerprint and to
one destination: change one address and the fingerprint changes and the approval lapses.

After the retention period the Parquet files are deleted; manifest, signature and membership
index remain, so "was this key in snapshot 123?" stays answerable without storing keys.

## Verifying a snapshot

1. Parse `manifest.json` and `signature.json`.
2. Compute the canonical bytes of the manifest ([manifest.md](manifest.md#canonical-form)).
3. Check `signature.fingerprint == "sha256:" + hex(sha256(canonical))`.
4. Check the Ed25519 signature over the canonical bytes with `signature.public_key`. Pin the
   workspace's public key (`GET /api/v1/workspaces/{id}/public-key`) when origin matters.
5. For every entry in `manifest.files`: the file's size and SHA-256 must match.
6. The membership index's SHA-256 must match and its size must equal `entries × 32`.

Reference implementations: `sdk/python` (`sealpod verify <dir>`) and `sdk/typescript`.
Both are exercised against [fixtures/v1](fixtures/v1).
