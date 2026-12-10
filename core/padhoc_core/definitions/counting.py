"""Who or what a question counts in its root dataset (ADR 0015)."""

from __future__ import annotations

from dataclasses import dataclass

from padhoc_core.catalog.schema import Dataset
from padhoc_core.definitions.sqltext import Dialect


@dataclass(frozen=True, slots=True)
class Counted:
    """Who or what a question counts in its root dataset, as SQL."""

    columns: list[str]  # the person column, then the row column that stands in for it
    key: str  # one value per person (or per row that names nobody)
    present: str  # the rows that can be counted at all
    record: str  # what the record key is hashed from


def counted_in(root: Dataset, key_column: str, dialect: Dialect) -> Counted:
    """A person is told apart by the person column, or the source's key. An empty text is no
    person, like NULL: otherwise everyone without a key would be one person together. With a
    row column, a row that names no person is counted on its own.

    The record key is hashed from the key when the person has one, so the same people get the
    same noise in a question as in a list preview, which only knows keys; otherwise from the
    person or row column, marked so an id never reads as a key."""
    person = root.counts_people_by(key_column)
    row = root.row_column

    def filled(name: str) -> str:
        return f"NULLIF({dialect.text(f'{root.name}.{name}')}, '')"

    def marked(mark: str, text: str) -> str:
        return f"{dialect.string(mark)} || {text}"

    def first(parts: list[str]) -> str:
        return parts[0] if len(parts) == 1 else "COALESCE(" + ", ".join(parts) + ")"

    row_ref = f"{root.name}.{row}"
    if person is None:
        return Counted(
            [row or ""], row_ref, f"{row_ref} IS NOT NULL", marked("row:", dialect.text(row_ref))
        )
    record = [filled(key_column)] if root.column(key_column) is not None else []
    if person != key_column:
        record.append(marked("person:", filled(person)))
    if row is None:
        return Counted(
            [person],
            f"{root.name}.{person}",
            f"{filled(person)} IS NOT NULL",
            f"{root.name}.{person}" if person == key_column else first(record),
        )
    return Counted(
        [person, row],
        first([marked("p:", filled(person)), marked("r:", dialect.text(row_ref))]),
        f"({filled(person)} IS NOT NULL OR {row_ref} IS NOT NULL)",
        first([*record, marked("row:", dialect.text(row_ref))]),
    )
