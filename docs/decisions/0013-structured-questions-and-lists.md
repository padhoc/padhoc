# 0013 — Agents ask structured questions and build structured lists; SQL moves to the admin side

**Status:** accepted · **Date:** 2026-11-15 · **Supersedes in part:** [0001](0001-sql-not-a-filter-language.md)
· **Builds on:** [0009](0009-agents-carry-deliveries.md), [0011](0011-living-lists-and-feeds.md)

## Context

The maintainer wants an agent to analyse the data before it builds a list: totals per group,
trends per month, overlaps between segments, charts and written conclusions, and then the list
that follows from them. Until now the only question an agent could ask was "how many people
would be on this list", because every query had to return the key column.

If Padhoc does not answer analytical questions, teams put a generic SQL connector next to it, and
those return rows to the model. Then "rows never enter the model" stops being true in practice.

Two things stand in the way of answering them with the SQL of ADR 0001:

1. **Numbers leak.** Two list previews the validator accepted could be subtracted to read a
   non-exportable column of one person:

   ```sql
   SELECT email FROM marketing_contacts WHERE country = 'NL'
   SELECT email FROM marketing_contacts WHERE country = 'NL'
     AND NOT (city = 'Zeist' AND events_attended = 37 AND internal_score > 0.7)
   ```

   Both are far above k, neither compares a sensitive column with a value, and the difference
   says whether one person's score is above 0.7. This is the tracker attack on statistical
   databases (Denning, Denning and Schwartz, 1979). A minimum group size does not stop it, and
   `GROUP BY` makes it easier. What stops it is noise that is the same every time the same people
   are counted, the cell key method that statistics offices use for their table builders (ABS
   TableBuilder, ONS custom datasets for Census 2021). Calibrating that noise needs to know what
   every number is: a count of people, a sum of one column, how many people stand behind it and
   how much the largest of them contributes. Arbitrary SQL (`sum(x) * 3 - avg(y)`) does not say.
2. **People cannot read SQL.** An approver who sees "active customers in NL or BE who ordered in
   the last 180 days" knows what they approve. A data protection officer who hears "the agent
   writes SQL against our database" is nervous, however tight the views are.

## Decision

1. **The catalog gives every column a role.** Next to `pii` and `exportable`, a column may say
   whether it can be filtered on (`filter`), grouped by (`group_by`, with `buckets` for numbers)
   and totalled (`measures: [sum, avg]`, with an optional per-person `cap`). Defaults follow from
   what the catalog already says: columns named `*_id` and the key column are identifiers (joins
   only); PII is only testable for `IS NULL`; enumerations, booleans, dates, integers and short
   text group; exportable numbers total; non-exportable columns filter but do nothing else unless
   an admin says so. A dataset may name its `time_column`. Admins keep writing SQL, in the
   catalog: views, segments, and now example definitions.
2. **One request shape for questions and lists.** A JSON definition, validated against the
   catalog: a root dataset (one row per person, holding the key), a `where` list of conditions
   (`field` with `eq`, `ne`, `in`, `not_in`, `gt`, `gte`, `lt`, `lte`, `between`, `is_null` or
   `within`; `segment`; `has` and `has_no` on a related dataset with its own `where`, `within`,
   `min_count` or a `total`; `any` for OR; `not`), and then:
   - for a **question** (`analyze`): `measures` (`people`, `<dataset>:count`, `<column>:sum`,
     `<column>:avg`) and `by` (columns, `<column>:month` and other time grains, numeric buckets,
     `segment:<slug>`), from the root and at most one related dataset;
   - for a **list** (`preview_query`, `create_snapshot`, `save_list` with `definition`): output
     `columns`, optional totals from a related dataset, `order_by`, `limit` and a `holdout`
     fraction.
3. **Padhoc writes the SQL, and the old locks still apply.** The compiler emits the source's
   dialect (PostgreSQL or Trino). The SQL validator then checks it like agent SQL (lists in list
   mode; questions in an aggregate mode that allows outputs without the key column), and the
   read-only role on the views runs it. A compiler bug still meets the validator and the views.
   Each related dataset is aggregated per person before it meets another table, so joins cannot
   double-count.
4. **Every number the model sees describes at least k people, and is perturbed consistently.**
   For questions:
   - a cell with fewer than k people (the workspace's k-threshold) is withheld;
   - each person gets a record key from the workspace's secret (`md5(salt || key)`); a cell's key
     is the sum of its people's record keys, so the same people always get the same noise,
     however the question was phrased, and asking again averages nothing away;
   - counts move by up to ±2;
   - sums and averages: each person's contribution is capped at `cap` when the catalog sets one;
     a cell where the two largest contributions make up more than 80% of the total is withheld
     (dominance rule); the published total moves by up to the largest single contribution;
   - there is no `min` or `max`: those are one person's value.
   Previews perturb their counts and distributions the same way. A sealed snapshot is exact
   for people, because the approver needs it, and perturbed for agents: sealing also builds an
   agent view (counts, distributions and the diff with its parent, perturbed by cell key), and
   that is all a token reads. A snapshot is rate limited and audited.
5. **Questions are kept and can be cited.** `analyze` stores the question and its protected
   answer. `deliver_snapshot` takes a `rationale` and the ids of the questions that led to the
   list; the approval page shows them, so a person approves an argued proposal, not a bare
   number.
6. **Holdouts.** A list may hold out a fraction of its people, chosen by a hash of the key and a
   seed, so the same people stay out on every refresh and the effect of a send can be measured.
7. **Agent SQL becomes an admin choice.** Each source has `agent_sql`. It is off for sources
   created from now on and on for sources that existed before, so nothing running breaks. With it
   off, `preview_query`, `create_snapshot` and `save_list` take only a definition, and a list
   saved as SQL stops refreshing until it is saved again. With it on, agent SQL keeps the rules
   of ADR 0001, and its functions now come from an allow-list instead of a deny-list.
   Questions never take SQL.
8. **Agents propose segments; admins publish them.** When a definition cannot express something
   (a sequence of orders, a ratio), the agent calls `propose_segment` with a SQL condition. It
   does nothing until an admin adds it to a catalog draft and publishes, the same pattern as
   `propose_destination`.

## Consequences

- New MCP tools `analyze` and `propose_segment`; `preview_query`, `create_snapshot` and `save_list`
  take `definition` or `query`; `deliver_snapshot` takes `rationale` and `questions`. The tool
  snapshot changes on purpose.
- New tables `questions` and `segment_proposals`; new columns `sources.agent_sql`,
  `snapshots.definition` and `snapshots.description`, `living_lists.definition`,
  `deliveries.rationale` and `deliveries.questions`. The manifest is unchanged: a structured
  snapshot records the SQL Padhoc wrote as its query text.
- The rule for contributors changes from "tool results are counts, distributions, masked
  examples and identifiers" to "every number a tool returns describes at least k people and is
  perturbed; rows never".
- The expressiveness ceiling is real. Attribute filters, "did or did not do X within N days",
  totals and segments cover the lists we have seen; sequences and ratios go through proposed
  segments, slower but reviewed.
- Noise is not a formal differential-privacy guarantee: many different trackers can still chip
  away at a cell. Rate limits and the audit log stay the backstop; a privacy budget per token can
  come later if a deployment needs one.
- Sources without SQL (ADR 0001's Shopify example) can compile the same definition to their own
  API.
