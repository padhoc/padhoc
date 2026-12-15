"""Conditions to SQL, checked against the catalog's column roles (ADR 0013).

The compiler is the first lock: it only knows fields the catalog published and only lets a
column do what its roles allow. The SQL it writes then meets the validator (second lock) and
the read-only role on the views (third). Every problem is collected, so an agent gets the whole
list in one round trip.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from padhoc_core.catalog.roles import TEMPORAL_TYPES
from padhoc_core.catalog.schema import Catalog, Column, Dataset
from padhoc_core.definitions.model import (
    AnyCondition,
    Condition,
    FieldCondition,
    HasCondition,
    SegmentCondition,
)
from padhoc_core.definitions.sqltext import Dialect
from padhoc_core.errors import QueryRejected

SYMBOLS = {"eq": "=", "ne": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}


@dataclass(frozen=True, slots=True)
class Scope:
    """A dataset as the SQL refers to it."""

    dataset: Dataset
    qualifier: str


@dataclass(frozen=True, slots=True)
class Related:
    """A dataset joined to the root: ``related.<related_column> = root.<root_column>``."""

    dataset: Dataset
    root_column: str
    related_column: str


@dataclass(slots=True)
class Compiler:
    catalog: Catalog
    purpose: str
    key_column: str
    dialect: Dialect
    problems: list[dict[str, str]] = field(default_factory=list)
    _aliases: int = 0

    # -- bookkeeping -----------------------------------------------------------------------------

    def fail(self, code: str, message: str, hint: str | None = None) -> None:
        problem = {"code": code, "message": message, **({"hint": hint} if hint else {})}
        if problem not in self.problems:
            self.problems.append(problem)

    def raise_problems(self) -> None:
        if not self.problems:
            return
        summary = (
            self.problems[0]["message"]
            if len(self.problems) == 1
            else f"{len(self.problems)} problems: "
            + "; ".join(p["message"] for p in self.problems[:3])
        )
        raise QueryRejected(summary, details={"problems": self.problems})

    def alias(self) -> str:
        self._aliases += 1
        return f"r{self._aliases}"

    # -- datasets --------------------------------------------------------------------------------

    def root(self, name: str | None, *, question: bool = False) -> Dataset | None:
        """The dataset a definition starts from: named, or the only one released for the
        purpose. A list leaves with the key, so its root holds the key column. A question only
        counts, so its root may also be a dataset whose people the catalog tells apart by a
        person column, or whose rows it lets stand in for them (ADR 0015)."""

        def holds_people(dataset: Dataset) -> bool:
            if question:
                return dataset.answers_questions(self.key_column)
            return dataset.column(self.key_column) is not None

        candidates = [d for d in self.catalog.datasets_for_purpose(self.purpose) if holds_people(d)]
        if name is None:
            if len(candidates) == 1:
                return candidates[0]
            self.fail(
                "dataset_required",
                "name the dataset the question is about ('dataset')"
                if question
                else "name the dataset with one row per person ('dataset')",
                f"candidates for purpose {self.purpose!r}: "
                + (", ".join(d.name for d in candidates) or "none"),
            )
            return None
        dataset = self._released(name)
        if dataset is None or holds_people(dataset):
            return dataset
        message = f"dataset {name!r} has no key column {self.key_column!r}"
        hint = "the root dataset must hold one row per person"
        if question:
            message += ", and the catalog names no person or row column for it"
            hint = "ask about a dataset with 'counts_people_by' or 'counts_rows_by'"
        elif dataset.answers_questions(self.key_column):
            hint = "it can be the root of a question, not of a list: a list leaves with the key"
        self.fail("not_a_person_dataset", message, hint)
        return None

    def related(self, root: Dataset, name: str) -> Related | None:
        dataset = self._released(name)
        if dataset is None:
            return None
        relation = root.relation(name)
        if relation is not None:
            root_column, related_column = relation.columns()
        elif (back := dataset.relation(root.name)) is not None:
            related_column, root_column = back.columns()
        else:
            self.fail(
                "no_relation",
                f"the catalog does not relate {name!r} to {root.name!r}",
                "related datasets: " + (", ".join(r.to for r in root.relations) or "none"),
            )
            return None
        if root.column(root_column) is None or dataset.column(related_column) is None:
            self.fail("bad_relation", f"the relation between {root.name} and {name} is unusable")
            return None
        return Related(dataset, root_column, related_column)

    def dataset(self, name: str) -> Dataset | None:
        """A dataset of the catalog released for the purpose, or ``None`` with a problem."""
        return self._released(name)

    def _released(self, name: str) -> Dataset | None:
        dataset = self.catalog.dataset(name)
        if dataset is None:
            known = ", ".join(d.name for d in self.catalog.datasets_for_purpose(self.purpose))
            self.fail(
                "unknown_dataset", f"dataset {name!r} is not in the catalog", f"known: {known}"
            )
            return None
        if self.purpose not in dataset.purposes:
            self.fail(
                "purpose_not_allowed",
                f"dataset {name!r} is not released for purpose {self.purpose!r}",
                f"allowed purposes: {', '.join(dataset.purposes) or 'none'}",
            )
            return None
        return dataset

    def column(self, dataset: Dataset, name: str) -> Column | None:
        column = dataset.column(name)
        if column is None:
            self.fail(
                "unknown_column",
                f"{dataset.name} has no column {name!r}",
                "columns: " + ", ".join(c.name for c in dataset.columns),
            )
        return column

    # -- conditions ------------------------------------------------------------------------------

    def conditions(
        self,
        items: Sequence[Condition],
        scope: Scope,
        *,
        root: Dataset | None = None,
    ) -> list[str]:
        """``root`` is set where ``has`` and ``has_no`` are allowed (on the person dataset)."""
        compiled = [self.condition(item, scope, root=root) for item in items]
        return [sql for sql in compiled if sql]

    def condition(self, item: Condition, scope: Scope, *, root: Dataset | None) -> str:
        if isinstance(item, FieldCondition):
            return self.field_condition(item, scope)
        if isinstance(item, SegmentCondition):
            return self.segment_condition(item, scope)
        if isinstance(item, HasCondition):
            if root is None:
                self.fail(
                    "nested_has",
                    "'has' and 'has_no' apply to people, not inside another condition on rows",
                )
                return ""
            return self.has_condition(item, scope)
        if isinstance(item, AnyCondition):
            parts = [self.condition(sub, scope, root=root) for sub in item.any]
            return "(" + " OR ".join(p or "TRUE" for p in parts) + ")"
        return f"NOT ({self.condition(item.not_, scope, root=root) or 'TRUE'})"

    def segment_condition(self, item: SegmentCondition, scope: Scope) -> str:
        segment = self.catalog.segment(item.segment)
        if segment is None:
            self.fail(
                "unknown_segment",
                f"segment {item.segment!r} is not in the catalog",
                "segments: " + (", ".join(s.slug for s in self.catalog.segments) or "none"),
            )
            return ""
        if segment.datasets and scope.dataset.name not in segment.datasets:
            self.fail(
                "segment_not_here",
                f"segment {item.segment!r} applies to {', '.join(segment.datasets)}, "
                f"not {scope.dataset.name}",
            )
            return ""
        return "({{segment:" + segment.slug + "}})"

    def field_condition(self, item: FieldCondition, scope: Scope) -> str:
        name = item.field
        if "." in name:
            dataset_name, name = name.rsplit(".", 1)
            if dataset_name != scope.dataset.name:
                self.fail(
                    "other_dataset",
                    f"{item.field!r} is not on {scope.dataset.name}",
                    "test rows of a related dataset with 'has' or 'has_no'",
                )
                return ""
        column = self.column(scope.dataset, name)
        if column is None:
            return ""
        roles = scope.dataset.roles(column, self.key_column)
        op, value = item.operator
        if not roles.filter:
            self.fail(
                "not_filterable",
                f"{scope.dataset.name}.{column.name} cannot be used in a condition",
                "identifiers only join datasets; ask an admin if you need it",
            )
            return ""
        if not roles.filter_values and op != "is_null":
            self.fail(
                "sensitive_filter",
                f"{column.name} is sensitive and can only be tested with is_null",
                "filter on other columns or a segment; an admin can publish one",
            )
            return ""
        expression = f"{scope.qualifier}.{column.name}"
        if op == "is_null":
            return f"{expression} IS {'' if value else 'NOT '}NULL"
        if op == "within":
            if column.type not in TEMPORAL_TYPES:
                self.fail("not_temporal", f"'within' needs a date or timestamp; {name} is not")
                return ""
            return self.dialect.within(expression, value)
        if op in ("in", "not_in"):
            if not value:
                self.fail("empty_list", f"{op} on {name} needs at least one value")
                return ""
            literals = [self.literal(column, v, op) for v in value]
            keyword = "IN" if op == "in" else "NOT IN"
            return f"{expression} {keyword} ({', '.join(literals)})"
        if op == "between":
            low, high = (self.literal(column, v, op) for v in value)
            return f"{expression} BETWEEN {low} AND {high}"
        return f"{expression} {SYMBOLS[op]} {self.literal(column, value, op)}"

    def literal(self, column: Column, value: Any, op: str) -> str:
        """A literal of the column's type, or a recorded problem and ``NULL``."""
        try:
            return _literal(self.dialect, column, value, op)
        except ValueError as exc:
            self.fail("bad_value", str(exc))
            return "NULL"

    def has_condition(self, item: HasCondition, scope: Scope) -> str:
        related = self.related(scope.dataset, item.dataset)
        if related is None:
            return ""
        alias = self.alias()
        body = self.related_body(related, scope, alias, item.where, item.within)
        if body is None:
            return ""
        if item.has_no is not None:
            return f"NOT EXISTS (SELECT 1 {body})"
        if item.total is not None:
            column = self.total_column(related.dataset, item.total, role="filter")
            comparison = item.comparison
            if column is None or comparison is None:
                return ""
            op, threshold = comparison
            total = f"(SELECT COALESCE(SUM({alias}.{column.name}), 0) {body})"
            return f"{total} {SYMBOLS[op]} {self.dialect.number(threshold)}"
        if item.min_count is not None and item.min_count > 1:
            return f"(SELECT COUNT(*) {body}) >= {item.min_count}"
        return f"EXISTS (SELECT 1 {body})"

    def related_body(
        self,
        related: Related,
        scope: Scope,
        alias: str,
        where: list[Condition],
        within: str | None,
    ) -> str | None:
        """``FROM related AS alias WHERE <join> AND <conditions>`` for a correlated subquery."""
        inner = Scope(related.dataset, alias)
        parts = [f"{alias}.{related.related_column} = {scope.qualifier}.{related.root_column}"]
        parts += self.conditions(where, inner)
        if within is not None:
            time = related.dataset.event_time()
            if time is None:
                self.fail(
                    "no_time_column",
                    f"{related.dataset.name} has no single time column for 'within'",
                    "use a field condition with 'within' on the column you mean",
                )
                return None
            parts.append(self.dialect.within(f"{alias}.{time.name}", within))
        return f"FROM {related.dataset.name} AS {alias} WHERE " + " AND ".join(parts)

    def total_column(self, dataset: Dataset, ref: str, *, role: str) -> Column | None:
        """A numeric column to sum, given as ``column`` or ``dataset.column``. ``role`` is
        ``filter`` for a condition on the total and ``export`` for a list column."""
        name = ref.rsplit(".", 1)[-1]
        if "." in ref and ref.rsplit(".", 1)[0] != dataset.name:
            self.fail("other_dataset", f"{ref!r} is not a column of {dataset.name}")
            return None
        column = self.column(dataset, name)
        if column is None:
            return None
        roles = dataset.roles(column, self.key_column)
        if column.type not in ("integer", "number"):
            self.fail("not_numeric", f"{dataset.name}.{name} is not a number")
            return None
        allowed = (
            column.exportable and "sum" in roles.measures
            if role == "export"
            else roles.filter_values
        )
        if not allowed:
            self.fail(
                "not_totalable",
                f"{dataset.name}.{name} cannot be totalled here",
                "a list column must be exportable; a condition needs a filterable column",
            )
            return None
        return column


def _literal(dialect: Dialect, column: Column, value: Any, op: str) -> str:
    """A literal of the column's type. Raises ``ValueError`` with a readable reason."""
    if column.type in ("integer", "number"):
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValueError(f"{column.name} is a number")
        return dialect.number(value)
    if column.type == "boolean":
        if op not in ("eq", "ne") or not isinstance(value, bool):
            raise ValueError(f"{column.name} is true or false (eq, ne, is_null)")
        return dialect.boolean(value)
    if column.type == "date":
        return dialect.date(date.fromisoformat(str(value)[:10]))
    if column.type == "timestamp":
        return dialect.timestamp(datetime.fromisoformat(str(value)))
    if op not in ("eq", "ne", "in", "not_in"):
        raise ValueError(f"{column.name} is text: use eq, ne, in or not_in")
    if not isinstance(value, str):
        raise ValueError(f"{column.name} is text")
    if column.allowed_values is not None and value not in column.allowed_values:
        raise ValueError(
            f"{value!r} is not a value of {column.name} ({', '.join(column.allowed_values)})"
        )
    return dialect.string(value)
