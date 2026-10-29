# 0011 — Living lists refresh on the agent's call; feeds hand platforms the latest approved file

**Status:** accepted · **Date:** 2026-10-30 · **Builds on:** [0009](0009-agents-carry-deliveries.md),
[0010](0010-approval-rules.md)

## Context

The maintainer wants an agent to run marketing orchestration through the day or the week:
build segments, keep them current in the channels, set up the creatives. With snapshots alone
the agent has to resend the same SQL every time and nothing ties one week's list to the next,
except a list name that happens to match.

The obvious alternative is reverse ETL: a saved model that a scheduler runs and a sync that
pushes changes to each platform. The maintainer rejected Padhoc-run push workers on
2026-10-29 (0009), and a sync approves a definition, not the rows that leave. Padhoc's unit
stays the frozen file a person or a rule approved (0010).

Two more facts shape this. Some platforms pull a file on their own schedule (Google's Data
Manager reads from HTTPS, Cloud Storage or S3; several ESPs import from a URL), so a stable
address is all they need. And organisations with a lakehouse often ask for "direct queries" so
that systems always see the current segment; for rows that leave, that would make the
definition the unit again, which is what this decision avoids.

## Decision

1. **A living list is a saved definition.** It holds a source, a purpose, a validated query, a
   list name and optionally a destination. An agent token saves it within its scopes; saving
   moves no data, so no admin activation is needed. Saving again under the same name changes
   the definition and raises its version; the audit log keeps the definition before and after.
2. **A refresh is a snapshot.** `refresh_list` seals the stored query again as a child of the
   list's last sealed snapshot, so its report says how many entered and left. The query is
   validated again against the catalog published at that moment.
3. **Delivery follows the seal, with the refresher's rights.** When the list names a
   destination, the worker requests the delivery as soon as the snapshot is sealed, on behalf
   of the token or member that asked for the refresh, with that principal's scopes checked
   again. A revoked token's refresh is sealed but not delivered, and the audit log says why.
   Then the destination's rules (0010) or a person decide on that exact file. With
   `max_change`, the first delivery of a list meets a person and refreshes are measured against
   that person's approval.
4. **Padhoc keeps no schedule.** The agent's runtime decides when to refresh (a routine, a cron
   job, a person asking). Padhoc stays a system that answers requests and runs nothing on its
   own initiative, and "Padhoc does not sync" holds: each refresh is one sealed file and one
   approval.
5. **Feeds are a reference transport.** A `feed` destination has a stable address per list
   name, `/api/v1/feeds/<secret>/<list-name>.csv`, that serves the latest approved rendition
   (CSV, one file). The secret is shown to the admin once and can be replaced. Every fetch is
   checked like a delivery (approval for this fingerprint, snapshot still active, file hash)
   and written to the audit log; the response carries the fingerprint as its ETag. Nothing in
   storage is overwritten: the address resolves to immutable objects.
6. **A file stays in its feed until a newer approval replaces it.** The delivery stays
   `approved` while it is served, so a deletion request still moves it to a child snapshot
   without that person. When a newer file is approved for the same list name, the previous
   delivery becomes `delivered` if a platform fetched it, or `expired` if none did.
7. **Agents never see a feed's address.** They see the destination, its transport and its
   rules, and the status of each delivery.
8. **Direct queries stay for questions.** Counts and distributions for the agent go through
   `preview_query`. Rows that leave are always a sealed file; Padhoc offers no live row query
   to another system.

Out of scope, each for a decision of its own: delta files (who entered and who left, as keys)
for platforms with add and remove APIs; living lists that refresh on a schedule kept by
Padhoc; consent and outcomes flowing back from platforms as suppression.

## Consequences

- New table `living_lists`; snapshots get `list_id`; destinations get `feed_secret_hash`.
- New MCP tools `save_list`, `list_lists`, `get_list` and `refresh_list`, with REST twins under
  `/workspaces/{id}/lists`; `api/tests/snapshots/mcp_tools.json` changes on purpose. There is
  no tool for a feed's address.
- `AGENTS.md`: "Padhoc does not sync" now names living lists and feeds as the ways a list stays
  current.
- A feed's secret is a bearer credential in a URL. It ends up in the platform's configuration
  and possibly its logs. Mitigations: approval per file, audit per fetch, replacing the secret
  stops the old address, and the file is gone when the snapshot expires. Platforms that can
  send credentials another way (S3 access keys, a header) are better served by the S3
  destination or a pull grant.
- The console shows the feed address once after creation and offers a new one. A page for
  living lists in the console is still to come; the API and MCP are complete.
