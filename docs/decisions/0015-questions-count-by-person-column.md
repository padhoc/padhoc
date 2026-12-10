# 0015 — Questions count people by a person column, and rows where nobody is named; only a list needs the key

**Status:** accepted · **Date:** 2026-12-10 · **Builds on:** [0013](0013-structured-questions-and-lists.md)

## Context

A source has one key: a column and a type (e-mail, phone or id). ADR 0013 gave it two jobs. It
is what a file leaves with, and it is who counts as one person in a question: `analyze` starts
from a dataset that holds the key column and counts its distinct values.

Those jobs pull apart. An organisation that mails its lists chooses e-mail as the key, and from
then on every number is about people with an address. A customer who bought at the counter and
left no address is in no total. Choosing the customer id instead counts everyone, but then no
e-mail destination accepts the list. Whoever sets up a source has to pick which half works.

The numbers were also wrong in a quieter way. Rows with an empty key were not left out: they
were grouped as one person. In a test view of 12,499 people of whom 8,333 have an address, a
question counted 8,334. That one extra person carries the orders of 4,166 people, which the
noise takes for one very large contribution and the dominance rule for a reason to withhold the
total.

Order lines made it worse. A dataset with one row per line is about people only where a line
names one, and the e-mail column of such a table is often empty. Asked directly, it also gave
wrong totals: the compiler assumed one row per person and took a person's value once, so of a
buyer's lines only the largest was counted. In a test shop with 6,667 lines and 163,322 in
revenue per category, a question about the lines returned 15,880. Asked through the contacts
dataset it returned 89,995: only the lines of people who are a contact. Neither number says
it is partial.

When answers are incomplete, people look for them elsewhere. ADR 0013 already says where: a
generic SQL connector next to Padhoc, and rows in the model.

## Decision

1. **A dataset may name a person column.** `person_column` in the catalog is the column every
   person in a one-row-per-person dataset has, such as a customer id. Questions count people by
   it. Without it they count by the source's key, as before. The key stays a setting of the
   source, because sources that share a template may deliver by different keys; who is a
   person is a fact about the views, so it lives in the catalog and is published with it.
2. **A question needs a person, a list needs a key.** The root of a question is a dataset with
   a person column, or one that holds the key column. The root of a list holds the key column.
   A view with no contact details at all can answer questions and can never make a list.
3. **Nobody is counted as a group.** Rows without the column that tells people apart are left
   out of a question, and an empty text is no person, like NULL. The answer says what it
   counted by (`counted_by`), and when that is the key and the catalog does not say every row
   has one, it warns that rows without a key are not in the numbers. The warning follows from
   the catalog, never from the rows.
4. **Everyone counted has a record key.** The cell key method needs a stable number per person.
   It is hashed from the person's key when they have one, and from the person column otherwise.
   So the people a list preview can count get the same noise in a question as in the preview,
   and people without a key are protected like anyone else: two answers that differ by one of
   them differ by noise.
5. **A list holds only people with a key.** The SQL Padhoc writes for a list leaves out rows
   without one, and agent SQL is wrapped to do the same. Such a row could not leave in a file,
   and a count that included it could not be protected on that side, where a person is known
   by their key alone.
6. **The person column is an identifier.** It joins datasets and tells people apart. It is
   never a dimension or a measure, whatever the catalog says about the column.
7. **A person's rows add up.** A question about one dataset, without a related one, takes
   what a person adds to a group as the sum of their rows. So a dataset with many rows per
   person, such as orders, can be asked about directly, and still every number is counted,
   capped and perturbed per person.
8. **A row that names no person may count as one.** A dataset with many rows per person may
   name a `row_column` in the catalog, such as a line id. A row whose person column is empty
   then counts as one person of its own instead of being left out, so totals are complete. A
   person who is named is always one person, however many rows they have: the row column
   never replaces the person. A dataset that names no person at all (scans at a gate,
   products) can be asked about by its row column alone.
9. **Whoever publishes the catalog decides that.** Padhoc cannot tell whether twelve lines
   without a name are twelve buyers or one. Naming a row column says they may be counted as
   twelve: the threshold, the noise and the dominance rule then apply per row for those rows.
   The default stays to leave them out. Prefer the coarsest id that one buyer's rows share (an
   order id over a line id), and do not name a row column on a dataset whose rows name the
   person in a column the catalog does not use as the person column.
10. **Rows are counted where they are not people.** `<dataset>:count` counts the rows of the
    question's own dataset only when it has a row column; elsewhere it would be the people
    under a second name with their own noise. Such a dataset takes no related dataset in a
    question: the join would repeat each row. From the side of a dataset with one row per
    person it stays a related dataset as before.
11. **Still no rows.** An agent that only asks, and needs no file, gets totals about everyone.
    It does not get records.

## Consequences

- The catalog gains `person_column` and `row_column` per dataset; `describe_source` and
  `get_dataset` report `counts_people_by` and `counts_rows_by`; an answer carries `counted_by`
  (`lines.email, else lines.line_id`). No migration: catalogs and answers are stored as
  documents, and a catalog without the fields behaves as before, with two exceptions: rows
  with an empty key are no longer one person, and a question about a dataset with many rows
  per person now returns the sum of a person's rows where it returned the largest.
- "Every number describes at least k people" now reads: at least k people, where a row that
  names nobody counts as one when the catalog names a row column. With a row column, one
  unnamed buyer with k lines in a group passes the threshold. Their rows carry no name, the
  numbers are still perturbed and the agent still sees no row, but the count behind the number
  is of rows, not of people. That is the price of complete totals, and it is opt-in per
  dataset.
- In a dataset with a row column `people` is named buyers plus unnamed rows. An agent that
  wants the named ones adds `is_null: false` on the key.
- A question and the list built from the same `where` can differ in size. The question counts
  everyone who matches; the list holds those with a valid key. An agent can ask how many have
  one with `is_null` on the key.
- Reports of sealed snapshots no longer count rows with an empty key as invalid: they are not
  read. Keys that are present and malformed are still dropped and counted.
- A question that uses a related dataset still needs a root with one row per person. Nothing
  checks it unless the catalog names a row column, which refuses the join: in a root with
  many rows per person and no row column, a person's own values are taken once.
- People counted through a dataset without the key column get their record key from the person
  column, also when another dataset knows their key. The same people can then be counted with
  two different noises, one per dataset. It stops at two.
- A dataset becomes a possible root of a question when the catalog names a person or row
  column for it. Where a purpose then has more than one, an agent names the dataset; the
  refusal lists the candidates.
