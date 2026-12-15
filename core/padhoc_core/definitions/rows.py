"""A file of rows (ADR 0016): one row per row of a dataset, such as order lines, instead of one
per person. The file still says whose rows are in it, by the source's key.

The key comes from the dataset when it holds the key column, and otherwise from the dataset
that does (``people``), joined on that dataset's person column or key so a row meets at most
one person. A row that names a person without a key is left out: it could not be indexed,
shown or erased. A row that names nobody stays: it is about nobody.

The SELECT returns the columns that leave, then the key and the row column when they were not
listed. Those two stay inside the sealed snapshot: the key for the membership index and
erasure, the row column to tell rows that name nobody apart when counts are perturbed. Only a
rendition of the listed columns ever leaves.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from padhoc_core.catalog.schema import Catalog, Dataset
from padhoc_core.definitions.conditions import Compiler, Related, Scope
from padhoc_core.definitions.lists import DEFAULT_HOLDOUT_SEED, CompiledList
from padhoc_core.definitions.model import ListColumn, ListDefinition
from padhoc_core.definitions.sqltext import Dialect

PEOPLE_ALIAS = "padhoc_people"


@dataclass(frozen=True, slots=True)
class RowFile:
    """What a file of rows is made of. Kept in the snapshot's schema and its manifest."""

    dataset: str
    row_column: str
    people: str | None  # the dataset the key was joined from; None when the rows hold it
    hidden: list[str] = field(default_factory=list)  # outputs that never leave
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "per": "row",
            "dataset": self.dataset,
            "row_column": self.row_column,
            "people": self.people,
            "hidden": list(self.hidden),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> RowFile | None:
        if not data or data.get("per") != "row":
            return None
        return cls(
            dataset=str(data["dataset"]),
            row_column=str(data["row_column"]),
            people=data.get("people"),
            hidden=[str(name) for name in data.get("hidden") or []],
        )


def row_file(schema: dict[str, Any] | None) -> RowFile | None:
    """The file of rows a snapshot's stored schema describes, or ``None`` for a list."""
    return RowFile.from_dict((schema or {}).get("rows"))


def leaving_columns(schema: dict[str, Any] | None) -> list[str]:
    """The columns of a snapshot that may leave: all of a list's, the listed ones of a file."""
    rows = row_file(schema)
    hidden = set(rows.hidden) if rows else set()
    names = [str(c.get("name")) for c in (schema or {}).get("columns", [])]
    return [name for name in names if name not in hidden]


def compile_rows(
    catalog: Catalog,
    definition: ListDefinition,
    *,
    purpose: str,
    key_column: str,
    dialect: Dialect,
) -> CompiledList:
    """Raises ``QueryRejected`` listing every problem, like ``compile_list``."""
    compiler = Compiler(catalog, purpose, key_column, dialect)
    root = _root(compiler, catalog, purpose, definition.dataset)
    if root is None or root.row_column is None:
        compiler.raise_problems()
        raise AssertionError("unreachable")
    scope = Scope(root, root.name)

    join = ""
    people: str | None = None
    warnings: list[str] = []
    # Root columns that name a person: a row with any of them set and no key is left out.
    naming = [root.person_column] if root.person_column not in (None, key_column) else []
    if root.column(key_column) is not None:
        if definition.people is not None:
            compiler.fail(
                "people_not_needed",
                f"{root.name} holds the key column {key_column!r} itself",
                "leave out 'people'",
            )
        key_ref = f"{root.name}.{key_column}"
    else:
        related = _people(compiler, catalog, purpose, root, definition.people)
        if related is None:
            compiler.raise_problems()
            raise AssertionError("unreachable")
        people = related.dataset.name
        join = (
            f" LEFT JOIN {people} AS {PEOPLE_ALIAS} ON "
            f"{PEOPLE_ALIAS}.{related.related_column} = {root.name}.{related.root_column}"
        )
        key_ref = f"{PEOPLE_ALIAS}.{key_column}"
        if related.root_column not in naming:
            naming.append(related.root_column)
    # A row needs its row column: rows that name nobody are told apart by it.
    where = [f"{root.name}.{root.row_column} IS NOT NULL"]
    if naming:
        unnamed = " AND ".join(f"{root.name}.{name} IS NULL" for name in naming)
        where.append(f"({key_ref} IS NOT NULL OR ({unnamed}))")
        warnings.append(
            f"rows of people who have no {key_column}"
            + (f" in {people}" if people else "")
            + " are left out: a file records whose rows it holds by the key"
        )
    where += compiler.conditions(definition.where, scope, root=root)

    outputs: list[str] = []
    names: list[str] = []
    for item in definition.columns:
        if isinstance(item, ListColumn):
            compiler.fail(
                "not_in_a_file_of_rows",
                f"column {item.name!r} is computed from a related dataset",
                "a file of rows takes columns of its own dataset",
            )
            continue
        if item in names:
            continue
        if item == key_column:
            outputs.append(key_ref)
            names.append(item)
            continue
        if "." in item:
            compiler.fail(
                "other_dataset",
                f"{item!r} is on a related dataset",
                "a file of rows takes columns of its own dataset",
            )
            continue
        column = compiler.column(root, item)
        if column is None:
            continue
        if not column.exportable:
            compiler.fail(
                "column_not_exportable",
                f"{root.name}.{item} is not exportable",
                "it can be used in conditions and order_by, not as a column",
            )
            continue
        outputs.append(f"{root.name}.{item}")
        names.append(item)
    if not definition.columns:
        compiler.fail(
            "columns_required",
            "a file of rows leaves with the columns you list, and none are listed",
            "name the columns of " + root.name + " in 'columns'",
        )

    hidden: list[str] = []
    if key_column not in names:
        outputs.append(key_ref)
        hidden.append(key_column)
    if root.row_column not in names:
        outputs.append(f"{root.name}.{root.row_column}")
        hidden.append(root.row_column)

    order: list[str] = []
    for entry in definition.order_by:
        direction = " DESC" if entry.desc else ""
        if entry.field in names:
            order.append(f"{entry.field}{direction}")
            continue
        column = compiler.column(root, entry.field)
        if column is None:
            continue
        if not root.roles(column, key_column).filter_values:
            compiler.fail("not_orderable", f"{root.name}.{entry.field} cannot order a file")
            continue
        order.append(f"{root.name}.{entry.field}{direction}")
    if order or definition.limit is not None:
        order.append(f"{root.name}.{root.row_column}")  # a stable order makes LIMIT reproducible

    compiler.raise_problems()
    sql = f"SELECT {', '.join(outputs)} FROM {root.name}{join}"
    if where:
        sql += " WHERE " + " AND ".join(where)
    if order:
        sql += " ORDER BY " + ", ".join(order)
    if definition.limit is not None:
        sql += f" LIMIT {definition.limit}"
    return CompiledList(
        sql=sql,
        dataset=root.name,
        columns=names,
        holdout=None,
        holdout_seed=DEFAULT_HOLDOUT_SEED,
        rows=RowFile(
            dataset=root.name,
            row_column=root.row_column,
            people=people,
            hidden=hidden,
            warnings=warnings,
        ),
    )


def _root(compiler: Compiler, catalog: Catalog, purpose: str, name: str | None) -> Dataset | None:
    """The dataset whose rows the file holds: one the catalog names a row column for."""
    candidates = [d for d in catalog.datasets_for_purpose(purpose) if d.row_column]
    if name is None:
        if len(candidates) == 1:
            return candidates[0]
        compiler.fail(
            "dataset_required",
            "name the dataset whose rows the file holds ('dataset')",
            f"datasets with counts_rows_by for purpose {purpose!r}: "
            + (", ".join(d.name for d in candidates) or "none"),
        )
        return None
    dataset = compiler.dataset(name)
    if dataset is not None and dataset.row_column is None:
        compiler.fail(
            "no_row_column",
            f"the catalog names no row column for {name!r}, so it cannot be a file of rows",
            "an admin can name one (row_column) in the catalog; until then, ask questions "
            "about it or make a list of the people",
        )
        return None
    return dataset


def _people(
    compiler: Compiler, catalog: Catalog, purpose: str, root: Dataset, name: str | None
) -> Related | None:
    """The dataset that holds the key for the rows' people, joined so a row meets at most one
    person: on its person column, or on the key itself."""
    key = compiler.key_column
    if name is None:
        candidates = [
            d.name
            for d in catalog.datasets_for_purpose(purpose)
            if d.column(key) is not None
            and (root.relation(d.name) is not None or d.relation(root.name) is not None)
        ]
        if len(candidates) != 1:
            compiler.fail(
                "people_required",
                f"{root.name} has no key column {key!r}; name the dataset that holds it ('people')",
                "related datasets with the key for this purpose: "
                + (", ".join(candidates) or "none"),
            )
            return None
        name = candidates[0]
    related = compiler.related(root, name)
    if related is None:
        return None
    dataset = related.dataset
    if dataset.column(key) is None:
        compiler.fail("no_key_column", f"{dataset.name} has no key column {key!r}")
        return None
    if related.related_column not in (dataset.person_column, key):
        compiler.fail(
            "people_join_not_unique",
            f"{root.name} joins {dataset.name} on {related.related_column}, which is not its "
            "person column, so a row could meet several people",
            f"an admin can name {related.related_column} as the person column of "
            f"{dataset.name}, or relate the datasets on it",
        )
        return None
    return related
