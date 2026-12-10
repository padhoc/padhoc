"""Column roles: what a structured definition may do with a column (ADR 0013)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from padhoc_core.catalog.schema import Column

TEMPORAL_TYPES = frozenset({"timestamp", "date"})
NUMERIC_TYPES = frozenset({"integer", "number"})


@dataclass(frozen=True, slots=True)
class ColumnRoles:
    """What a structured definition may do with a column (ADR 0013)."""

    identifier: bool
    filter: bool
    filter_values: bool
    group_by: bool
    measures: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "filter": "is_null only" if self.filter and not self.filter_values else self.filter,
            "group_by": self.group_by,
            "measures": list(self.measures),
        }


def column_roles(
    column: Column, key_column: str, person_column: str | None, row_column: str | None
) -> ColumnRoles:
    """Explicit settings win; otherwise the defaults of ADR 0013. PII and the key column are
    never grouped or totalled, and only tested for ``IS NULL``. A dataset's person column and
    row column are identifiers whatever they are called: they tell people and rows apart, and
    are never grouped or totalled (ADR 0015)."""
    counted_by = (person_column, row_column)
    identifier = column.name in (key_column, *counted_by, "id") or column.name.endswith("_id")
    plain = column.type not in ("json", "other")
    filter_ = column.filter if column.filter is not None else plain and not identifier
    if column.pii or column.name == key_column:
        return ColumnRoles(
            identifier=identifier,
            filter=True,
            filter_values=False,
            group_by=False,
            measures=(),
        )
    if column.name in counted_by:
        return ColumnRoles(
            identifier=True,
            filter=filter_,
            filter_values=filter_,
            group_by=False,
            measures=(),
        )
    groupable = (
        column.allowed_values is not None
        or column.buckets is not None
        or column.type in ("text", "boolean", "integer", *TEMPORAL_TYPES)
    )
    group_by = (
        column.group_by
        if column.group_by is not None
        else groupable and plain and not identifier and column.exportable
    )
    if column.type == "number" and column.buckets is None:
        group_by = False
    if column.type not in NUMERIC_TYPES:
        measures: tuple[str, ...] = ()
    elif column.measures is not None:
        measures = tuple(column.measures)
    else:
        measures = ("sum", "avg") if not identifier and column.exportable else ()
    return ColumnRoles(
        identifier=identifier,
        filter=filter_,
        filter_values=filter_,
        group_by=group_by,
        measures=measures,
    )
