# 0006 — AGPL-3.0 core, Apache-2.0 spec and SDKs, CLA

**Status:** accepted · **Date:** 2026-10-27

## Context

Sealpod should be genuinely open source, self-hostable and forkable, while the maintainer
intends to run a hosted version and wants the snapshot format to become a standard that others
adopt freely.

## Decision

- `api/`, `worker/`, `core/`, `console/`, `deploy/`, `examples/`: AGPL-3.0-only. Whoever offers
  Sealpod as a service shares their changes. Common in this category (Plunk, listmonk, Keila,
  Notifuse).
- `spec/`, `sdk/python/`, `sdk/typescript/`: Apache-2.0. Anyone can implement the format and
  verify snapshots without a copyleft obligation.
- `docs/`: CC-BY-4.0.
- Contributors sign a CLA (cla-assistant) that permits relicensing the core; this is stated in
  the README so nobody is surprised later. FSL was considered and rejected because it is not
  OSI open source.
- "Sealpod" is a trademark; the code is open, the name protects the hosted service.

## Consequences

- Hosted-only code (sign-up, billing, limits) lives in a private repository; the boundary is
  documented in the README and nothing public depends on it.
- The AGPL server may import the Apache SDK (it does, for the spec primitives); the reverse
  would not be allowed and is prevented by the package layout.
