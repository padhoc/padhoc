# 0008 — Spec primitives live in the Apache SDK and the server imports them

**Status:** accepted · **Date:** 2026-10-27

## Context

Canonical JSON, fingerprints, signatures, key normalization and the membership index must be
implemented identically by the server (which writes snapshots) and by consumers (which verify
them). Two implementations drift; one implementation in the AGPL core could not be reused by
Apache consumers.

## Decision

The reference implementation of every spec primitive is the `sealpod` Python package in
`sdk/python` (Apache-2.0). The AGPL server depends on it and never reimplements any of it. The
TypeScript SDK is a second implementation held to the same fixtures (`spec/fixtures`), which
CI regenerates and checks for drift.

## Consequences

- A bug fix in a primitive lands once and ships to consumers through the SDK release.
- The fixtures are the contract between languages; a change to them is a spec change.
- The SDK must stay dependency-light (cryptography, httpx; pyarrow and phonenumbers optional)
  so that consumers can install it anywhere.
