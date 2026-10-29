# 0010 — Approval rules decide on the frozen file, with more than purpose and size

**Status:** accepted · **Date:** 2026-10-29 (built 2026-10-30) · **Amends:** [0002](0002-approval-in-padhoc.md)

## Context

The maintainer wants an agent to run the marketing orchestration itself: through the day or the
week it builds segments, delivers them to channels and sets up the creatives. That is tens of
deliveries a week per workspace. If a person has to approve each one, the person becomes either
the bottleneck or a rubber stamp. The maintainer decided on 2026-10-29 that not every delivery
needs a person and that rules may approve.

Automatic approval already exists (0002): a rule per destination with a purpose and a row cap
(`AutoApproveRule`, checked in `destinations.auto_approve_rule`). For orchestration that is too
coarse. A rule that allows `marketing` up to 50,000 rows approves a list with any columns, however
far it has moved from what a person last saw, as often as the agent asks.

Activation platforms approve definitions (an audience's settings, a sync's model), and the lists
that follow go out unseen. Padhoc's unit is the frozen file, and rules must keep it that way.

## Decision

1. **A rule decides on one fingerprint.** It is checked once, when the approval request for a
   sealed rendition is created, against facts about that file. It never approves a definition, a
   series or a future file. The approval binds to the fingerprint exactly as a person's does.
2. **Conditions.** A rule is a set of conditions that must all hold. `purpose` and `max_rows` are
   required, the rest optional.

   | Condition | Holds when |
   | --- | --- |
   | `purpose` | the snapshot's purpose matches |
   | `max_rows` | the file has at most this many rows |
   | `min_rows` | the file has at least this many rows. Defaults to the workspace's k-threshold, so a list small enough to single people out always goes to a person |
   | `columns` | every column in the file that leaves is on this list |
   | `max_change` | a person approved an earlier delivery under the same list name to the same destination, and the keys that entered or left since then, divided by that list's size, stay at or below this fraction |
   | `max_per_day` | fewer than this many deliveries to this destination were approved by a rule in the past 24 hours |

   `max_change` lets a living segment refresh without a person. The first delivery of a list
   always meets a person; refreshes go by rule while the list stays close to what that person saw.
   It measures against the last delivery a *person* approved, not the last delivery, so a series
   of small automatic steps cannot drift away from it. Entered and left come from the two
   snapshots' membership indexes (0004), which exist for diffs and outlive the data files.
3. **Only people set rules.** Owners and admins create, change and remove rules in the console or
   the admin API. Agent tokens cannot, and a destination an agent proposes starts without rules,
   as it does now. Every rule change goes into the audit log with the rule before and after. A
   changed rule applies to requests created after the change; pending requests stay with a person.
4. **The proof says why.** An approval by rule records the rule's id and version and the facts it
   checked: rows, columns, the delivery the change was measured against, the count for the past
   24 hours. When no rule holds, the request that goes to a person says per rule which condition
   failed ("34% changed since the delivery of 12 October; the rule allows 20%").
5. **People see what went out by rule.** The console lists deliveries approved by rule, and
   approvers get one digest a day naming them instead of a message per delivery. A person can
   switch a rule off at any time; files that already left stay in the log.
6. **Agents can read the rules.** `list_destinations` shows each destination's rules, so an agent
   can plan a refresh that will pass instead of guessing. Seeing the rules does not let an agent
   split a list to slip under them: a new list name has no person-approved delivery to measure
   against, and `max_per_day` caps how many lists go out.

Out of scope, each for a decision of its own: a cap on how often one person is contacted across
destinations (that needs a contact log with its own purpose and retention, not the membership
index), consent kept in a platform such as Brevo flowing back as suppression, and saved
definitions that refresh on a schedule.

## Consequences

- `AutoApproveRule` gains optional fields and existing rules stay valid. Because `min_rows`
  defaults to the k-threshold, existing rules become stricter for small lists, which is intended.
- Rules get an id and a version. They stay stored on the destination; old versions are kept as
  long as the audit log that refers to them.
- `max_change` needs the last person-approved delivery for (destination, list name) and a diff of
  two membership indexes. The worker computes it when it seals the rendition, so the check at
  request time is a lookup.
- The landing page says a person or a rule a person set approves. `AGENTS.md` ("after a human
  approved that exact rendition") and the README's approval section change the same way. "Agent
  tokens cannot approve" stays true.
- `api/tests/snapshots/mcp_tools.json` changes on purpose: `list_destinations` returns rules.
- Tests: each condition on its own, the measurement against the last person-approved delivery
  after automatic refreshes, the rolling 24-hour window of `max_per_day`, and a rule changed while
  a request is pending.
