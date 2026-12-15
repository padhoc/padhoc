# Versioning

The spec is versioned independently of the Padhoc code, in `padhoc_manifest_version` and
`padhoc_signature_version`.

- **Minor** (`1.0` → `1.1`): adds optional fields or new enumerated values. A 1.0 verifier
  must accept a 1.1 manifest (unknown fields are included in the canonical form and otherwise
  ignored).
- **Major** (`1.x` → `2.0`): changes the canonical form, the signature procedure, the index
  format or the meaning of a required field. Verifiers must refuse manifests of a major
  version they do not implement.
- Fixtures live in `fixtures/v{major}` and are frozen once a version is released; a change to
  a fixture is a spec change and gets a changelog entry.
- The code (API, worker, SDKs) follows semantic versioning on its own. A release notes which
  spec versions it writes and which it reads.

Proposals for spec changes are ADRs in `docs/decisions/` and are discussed in the open.

## Changes

- **1.1** (2026-12-15): files of rows ([ADR 0016](../docs/decisions/0016-files-of-rows.md)).
  Adds the optional `grain` object and the `dedupe.on` value `row_column`. In a manifest with
  `grain`, `membership_index.entries` counts the people named, not the rows. Manifests without
  `grain` are unchanged apart from their version.
