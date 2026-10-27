# 0001 — SQL with structural boundaries instead of a custom filter language

**Status:** accepted · **Date:** 2026-10-27

## Context

The agent has to express which rows it wants. Two options: a purpose-built filter language
(safe by construction, limited, must be learned from tool descriptions) or plain SQL (fully
expressive, well known to every model, but dangerous without boundaries).

## Decision

The agent writes ordinary SQL. The boundaries live around it:

1. The database enforces read-only access through a dedicated role on a schema of views; the
   views carry the policy (consent, visible rows, allowed columns).
2. A published catalog declares which datasets exist and for which purposes; what is not in
   it does not exist for the agent.
3. A structural validator (sqlglot) allows exactly one `SELECT`, only catalog datasets, the key
   column in the output, only exportable columns, no non-deterministic functions, with `now()`
   and `:asof` pinned to a recorded timestamp, and `{{segment:…}}` macros expanded server-side.
4. Row caps and statement timeouts per source.

## Consequences

- Claude writes excellent SQL; no learning curve, no expressiveness ceiling.
- The most likely failure, a valid query that forgets the consent filter, is solved by policy in
  the views, which a filter language would not have solved either.
- Sources without SQL (Shopify) will need a compiled filter language later; the validator's
  output (datasets, columns, resolved text) is the interface that language will target.
- `UNION`/`INTERSECT`/`EXCEPT` are rejected in v1 to keep output-column analysis simple.
