# 0002 — Approval always happens in Sealpod, bound to fingerprint and destination

**Status:** accepted · **Date:** 2026-10-27

## Context

Destinations may have their own approval (Rondo will; Brevo does not). A human must approve
*this* list, not "a list", which is only meaningful if the list cannot change afterwards.

## Decision

Every delivery creates an approval request in Sealpod. The approval binds to the snapshot's
fingerprint and to one destination (plus list name and purpose). It lapses when the
fingerprint changes, the destination changes or the snapshot expires. Only logged-in owners,
admins and approvers may decide; agent tokens have no tool and no endpoint for it. Automatic
approval is an explicit per-destination, per-purpose rule with a row cap. A system-made child
that only removes rows inherits the parent's approval; anything that adds or changes rows
needs a new decision.

## Consequences

- Two decisions can exist for one send (Sealpod approves the data transfer, the sender approves
  the send); two logs, one snapshot id connecting them.
- The approver must see enough to decide: report, query, purpose, catalog version, source,
  destination and mapping, and the diff with the previous snapshot in the series.
- Links in notifications open the request but never approve; a forwarded e-mail is never an
  approval.
