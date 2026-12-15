# 0016 — A file may hold one row per dataset row, and still says whose rows are in it

**Status:** accepted · **Date:** 2026-12-15 · **Builds on:** [0009](0009-agents-carry-deliveries.md),
[0013](0013-structured-questions-and-lists.md), [0015](0015-questions-count-by-person-column.md)

## Context

An agent was asked for a file with every order line of one month, to prepare a dataset for a
partner. Padhoc refused: a list starts from a dataset with one row per person, and order lines
are not that. A question about the lines works since ADR 0015, but a question returns totals,
not a file.

So the only road to that file is a generic SQL connector next to Padhoc, which puts the rows in
the model. ADR 0013 was written to close that road.

A file of order lines differs from a list in three ways:

- **One row is a line, not a person.** A buyer with twelve lines is in it twelve times, and a
  line sold at the counter names nobody.
- **The key rarely travels with it.** A partner who settles revenue or plans stock needs the
  product, the size, the amount and the day, not the buyer's address. The lines themselves
  often carry no address at all, only a customer id.
- **Counts mean something else.** Twelve lines are one person. A row count perturbed by ±2,
  as for a list, would tell how many lines one person has.

What a list promises has to survive all three: rows stay out of the model, a person approves
the exact file for one destination, and Padhoc can prove whose data was in it and erase it.

## Decision

1. **A list definition says what one row is.** `per: "person"` (the default) is a list as
   before. `per: "row"` is a file with one row per row of the dataset.
2. **Only datasets the catalog opened for it.** The dataset must have a `row_column` in the
   catalog, the opt-in of ADR 0015 that says its rows can be counted one by one. Without one
   the definition is refused, and the hint says an admin can name one. The file holds each
   matching row once per `row_column` value (first row wins).
3. **Whose rows they are is recorded by the source's key.** When the dataset holds the key
   column, the key is read from it. When it does not, Padhoc joins the dataset that holds the
   key (`people`, or the only one related to it and released for the purpose). The join uses
   that dataset's person column or key, so a row meets at most one person.
   - A row that names a person who has no key there is left out. It could not be indexed,
     shown to an approver or erased. The file warns about this; the warning comes from the
     catalog, never from the rows.
   - A row that names nobody stays in. It is about nobody.
4. **The key stays inside; only listed columns leave.** The sealed snapshot keeps the key and
   the row column, and its membership index holds one entry per person, however many rows they
   have. The file that leaves holds only the columns the definition lists. The key leaves only
   when it is listed too. So every delivery of a file of rows goes through a rendition
   (`rows_csv`) that writes the listed columns and nothing else.
5. **Only to destinations that take a file.** S3 (always as CSV, also when the destination is
   set to Parquet), feeds and agent destinations with the plain recipe accept it. E-mail
   platforms and hashed audience recipes need one person per row. Pull destinations hand out
   the sealed Parquet files and the index as they are. All three refuse a file of rows.
6. **The agent sees people and rows, protected per person.** A preview and a sealed file's
   agent view give:
   - the number of people, perturbed as a count and withheld below k (a row that names nobody
     counts as one person, as in ADR 0015);
   - the number of rows, as a total that each person contributes their rows to. It moves by up
     to the largest contribution, and is withheld when the two largest make up more than 80%.

   They give no distributions: a distribution of rows has the same problem, and `analyze`
   already answers it per person. Masked examples are shown as for a list, of the columns that
   leave. The approver sees the exact numbers, distributions and which columns leave.
7. **Erasure works as before.** A deletion request finds the person in the index, and the
   derived snapshot drops all of their rows.
8. **Spec 1.1.** The manifest gets an optional `grain` (`per`, `dataset`, `row_column`, and
   `columns`, the columns that leave). Its `dedupe` is `first-row-wins` on `row_column`, and its
   `membership_index.entries` counts people, not rows. A 1.0 verifier accepts it, as the
   versioning rules require.
9. **Not in a file of rows:** a holdout (it measures a send to people), columns computed from a
   related dataset, and agent SQL. A file of rows comes from a definition only.

## Consequences

- `preview_query`, `create_snapshot` and `save_list` take `per` and `people` in a definition.
  The MCP tool snapshot changes on purpose. A living list may be a file of rows: each refresh
  is a new sealed file and a new approval, and a feed serves the latest.
- A line without an address can still describe a person through its other columns (a street,
  a time, a rare product). What may leave is decided as for lists: by the catalog's
  `exportable` flags and by the person who approves the file.
- A file of rows is only as complete as the dataset that holds the key. When that view holds
  only people with consent, lines of everyone else are left out. Which view an admin releases
  for a purpose decides it.
- A question and a file with the same `where` can differ: the question counts every line, the
  file leaves out the lines of people without a key.
- No migration. What a file is made of is kept in the snapshot's schema and in its manifest.
