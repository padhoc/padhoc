"""Definitions in plain language, for the approval page and the audit log.

"marketing_contacts where country is NL or BE, in segment Active fan, and who have fan_orders
(category is ticket) in the last 180 days. Columns: email, first_name. 10% held out."
"""

from __future__ import annotations

from typing import Any

from padhoc_core.catalog.schema import Catalog
from padhoc_core.definitions.model import (
    AnyCondition,
    Condition,
    FieldCondition,
    HasCondition,
    ListColumn,
    ListDefinition,
    QuestionDefinition,
    SegmentCondition,
)
from padhoc_core.definitions.sqltext import duration_words

WORDS = {
    "eq": "is",
    "ne": "is not",
    "gt": "is above",
    "gte": "is at least",
    "lt": "is below",
    "lte": "is at most",
}


def describe_list(catalog: Catalog, definition: ListDefinition, *, dataset: str) -> str:
    rows = definition.per == "row"
    if rows:
        text = f"Every row of {dataset}"
        if definition.where:
            text += " where " + _join([_condition(catalog, c) for c in definition.where], "and")
    else:
        text = _people(catalog, definition.where, dataset)
    columns = [c if isinstance(c, str) else _column(c) for c in definition.columns]
    if columns:
        text += (". Only these columns leave: " if rows else ". Columns: ") + ", ".join(columns)
    if definition.order_by:
        text += ". Ordered by " + ", ".join(
            f"{o.field}{' descending' if o.desc else ''}" for o in definition.order_by
        )
    if definition.limit is not None:
        text += f". At most {definition.limit:,} {'rows' if rows else 'people'}"
    if definition.holdout:
        text += f". {_percent(definition.holdout)} held out"
    return text + "."


def describe_question(catalog: Catalog, question: QuestionDefinition, *, dataset: str) -> str:
    measures = [_measure(m) for m in question.measures]
    text = _join(measures, "and")
    if question.by:
        text += " by " + _join([_dimension(catalog, b) for b in question.by], "and")
    return f"{text[:1].upper()}{text[1:]}, among {_people(catalog, question.where, dataset)}."


def _people(catalog: Catalog, where: list[Condition], dataset: str) -> str:
    if not where:
        return f"everyone in {dataset}"
    return f"{dataset} where " + _join([_condition(catalog, c) for c in where], "and")


def _condition(catalog: Catalog, item: Condition) -> str:
    if isinstance(item, FieldCondition):
        return _field(item)
    if isinstance(item, SegmentCondition):
        segment = catalog.segment(item.segment)
        return f"in segment {segment.name or segment.slug if segment else item.segment}"
    if isinstance(item, HasCondition):
        return _has(catalog, item)
    if isinstance(item, AnyCondition):
        return "(" + _join([_condition(catalog, c) for c in item.any], "or") + ")"
    return f"not ({_condition(catalog, item.not_)})"


def _field(item: FieldCondition) -> str:
    op, value = item.operator
    name = item.field
    if op == "is_null":
        return f"{name} is empty" if value else f"{name} is filled in"
    if op == "within":
        return f"{name} in the last {duration_words(value)}"
    if op in ("in", "not_in"):
        values = _join([_value(v) for v in value], "or")
        return f"{name} {'is' if op == 'in' else 'is not'} {values}"
    if op == "between":
        return f"{name} is between {_value(value[0])} and {_value(value[1])}"
    return f"{name} {WORDS[op]} {_value(value)}"


def _has(catalog: Catalog, item: HasCondition) -> str:
    details = _join([_condition(catalog, c) for c in item.where], "and")
    rows = item.dataset + (f" ({details})" if details else "")
    period = f" in the last {duration_words(item.within)}" if item.within else ""
    if item.has_no is not None:
        return f"who have no {rows}{period}"
    comparison = item.comparison
    if item.total is not None and comparison is not None:
        op, threshold = comparison
        column = item.total.rsplit(".", 1)[-1]
        return f"whose total {column} of {rows}{period} {WORDS[op]} {_value(threshold)}"
    if item.min_count and item.min_count > 1:
        return f"who have at least {item.min_count} {rows}{period}"
    return f"who have {rows}{period}"


def _column(item: ListColumn) -> str:
    what = f"number of {item.count}" if item.count else f"total {item.sum}"
    period = f" in the last {duration_words(item.within)}" if item.within else ""
    return f"{item.name} ({what}{period})"


def _measure(ref: str) -> str:
    if ref == "people":
        return "people"
    head, _, kind = ref.partition(":")
    if kind == "count":
        return f"number of {head}"
    return f"{'sum' if kind == 'sum' else 'average'} of {head}"


def _dimension(catalog: Catalog, ref: str) -> str:
    if ref.startswith("segment:"):
        slug = ref.split(":", 1)[1]
        segment = catalog.segment(slug)
        return f"whether in segment {segment.name or slug if segment else slug}"
    head, _, grain = ref.partition(":")
    return f"{grain} of {head}" if grain else head


def _value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return f"{int(value):,}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def _percent(value: float) -> str:
    percent = value * 100
    return f"{int(percent)}%" if float(percent).is_integer() else f"{percent:.1f}%"


def _join(parts: list[str], word: str) -> str:
    parts = [p for p in parts if p]
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + f" {word} " + parts[-1]
