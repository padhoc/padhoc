"""Catalog data model.

A catalog describes the views of one source template: datasets, columns, relations, named
segments, a glossary and examples. The same document is what ``describe_source`` shows the
agent, what the SQL validator enforces and what structured definitions are checked against
(ADR 0013): every column has roles, which say whether an agent may filter on it, group by it
or total it. What is not in the catalog does not exist for the agent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import pairwise
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

ColumnType = Literal["text", "integer", "number", "boolean", "timestamp", "date", "json", "other"]
Measure = Literal["sum", "avg"]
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


class Column(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    type: ColumnType = "text"
    description: str = ""
    pii: bool = Field(default=False, description="Masked in reports; never shown to the agent")
    exportable: bool = Field(default=True, description="May appear in a snapshot's output columns")
    allowed_values: list[str] | None = Field(
        default=None, description="Enumerated values; reported as a distribution"
    )
    nullable: bool = True
    filter: bool | None = Field(
        default=None, description="May be used in a definition's conditions (default: not *_id)"
    )
    group_by: bool | None = Field(
        default=None, description="May be a dimension of a question (default: see ADR 0013)"
    )
    measures: list[Measure] | None = Field(
        default=None, description="Totals a question may ask for (default: exportable numbers)"
    )
    cap: float | None = Field(
        default=None, gt=0, description="Largest contribution one person makes to a total"
    )
    buckets: list[float] | None = Field(
        default=None, description="Ascending boundaries; a number is grouped into these ranges"
    )

    @field_validator("name")
    @classmethod
    def _ident(cls, value: str) -> str:
        if not _IDENT.match(value):
            raise ValueError(f"column name {value!r} must be a lowercase identifier")
        return value

    @field_validator("buckets")
    @classmethod
    def _ascending(cls, value: list[float] | None) -> list[float] | None:
        if value is not None and (not value or any(b <= a for a, b in pairwise(value))):
            raise ValueError("buckets must be a non-empty, strictly ascending list")
        return value

    def roles(self, key_column: str) -> ColumnRoles:
        """Explicit settings win; otherwise the defaults of ADR 0013. PII and the key column
        are never grouped or totalled, and only tested for ``IS NULL``."""
        identifier = self.name in (key_column, "id") or self.name.endswith("_id")
        plain = self.type not in ("json", "other")
        filter_ = self.filter if self.filter is not None else plain and not identifier
        if self.pii or self.name == key_column:
            return ColumnRoles(
                identifier=identifier,
                filter=True,
                filter_values=False,
                group_by=False,
                measures=(),
            )
        groupable = (
            self.allowed_values is not None
            or self.buckets is not None
            or self.type in ("text", "boolean", "integer", *TEMPORAL_TYPES)
        )
        group_by = (
            self.group_by
            if self.group_by is not None
            else groupable and plain and not identifier and self.exportable
        )
        if self.type == "number" and self.buckets is None:
            group_by = False
        if self.type not in NUMERIC_TYPES:
            measures: tuple[str, ...] = ()
        elif self.measures is not None:
            measures = tuple(self.measures)
        else:
            measures = ("sum", "avg") if not identifier and self.exportable else ()
        return ColumnRoles(
            identifier=identifier,
            filter=filter_,
            filter_values=filter_,
            group_by=group_by,
            measures=measures,
        )


class Relation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to: str
    join_on: str = Field(
        description="Join expression or shared column, e.g. 'fan_id' or 'm.fan_id = o.fan_id'"
    )
    description: str = ""

    def columns(self) -> tuple[str, str]:
        """(column on this dataset, column on ``to``) for a shared column or an equality."""
        if "=" not in self.join_on:
            name = self.join_on.strip()
            return name, name
        left, right = (part.strip().rsplit(".", 1)[-1] for part in self.join_on.split("=", 1))
        return left, right


class Dataset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="View name inside the views schema")
    description: str = ""
    grain: str = Field(default="", description="What one row means, e.g. 'one row per fan'")
    purposes: list[str] = Field(
        default_factory=list, description="Purposes this dataset may be used for"
    )
    columns: list[Column] = Field(default_factory=list)
    relations: list[Relation] = Field(default_factory=list)
    time_column: str | None = Field(
        default=None,
        description="When a row happened; what 'within' means for this dataset in a definition",
    )

    @field_validator("name")
    @classmethod
    def _ident(cls, value: str) -> str:
        if not _IDENT.match(value):
            raise ValueError(f"dataset name {value!r} must be a lowercase identifier")
        return value

    @model_validator(mode="after")
    def _unique_columns(self) -> Dataset:
        names = [column.name for column in self.columns]
        duplicates = {name for name in names if names.count(name) > 1}
        if duplicates:
            raise ValueError(f"dataset {self.name}: duplicate columns {sorted(duplicates)}")
        if self.time_column and self.column(self.time_column) is None:
            raise ValueError(f"dataset {self.name}: time_column {self.time_column!r} is unknown")
        return self

    def column(self, name: str) -> Column | None:
        for column in self.columns:
            if column.name == name:
                return column
        return None

    @property
    def exportable_columns(self) -> list[Column]:
        return [column for column in self.columns if column.exportable]

    def event_time(self) -> Column | None:
        """The named ``time_column``, or the only date or timestamp column."""
        if self.time_column:
            return self.column(self.time_column)
        temporal = [column for column in self.columns if column.type in TEMPORAL_TYPES]
        return temporal[0] if len(temporal) == 1 else None

    def relation(self, to: str) -> Relation | None:
        for relation in self.relations:
            if relation.to == to:
                return relation
        return None


class Segment(BaseModel):
    """A named, reusable predicate: ``{{segment:active_fan}}`` in a query."""

    model_config = ConfigDict(extra="forbid")

    slug: str
    name: str = ""
    description: str = ""
    definition: str = Field(description="SQL boolean expression; may use :asof")
    datasets: list[str] = Field(
        default_factory=list, description="Datasets this segment applies to (empty = any)"
    )

    @field_validator("slug")
    @classmethod
    def _ident(cls, value: str) -> str:
        if not _IDENT.match(value):
            raise ValueError(f"segment slug {value!r} must be a lowercase identifier")
        return value


class GlossaryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    term: str
    definition: str


class ExampleQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    purpose: str
    query: str
    description: str = ""


class ExampleDefinition(BaseModel):
    """A structured question or list (ADR 0013), shown to agents next to the SQL examples."""

    model_config = ConfigDict(extra="forbid")

    name: str
    purpose: str
    kind: Literal["question", "list"]
    definition: dict[str, Any]
    description: str = ""


class Catalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = ""
    description: str = ""
    datasets: list[Dataset] = Field(default_factory=list)
    segments: list[Segment] = Field(default_factory=list)
    glossary: list[GlossaryEntry] = Field(default_factory=list)
    example_queries: list[ExampleQuery] = Field(default_factory=list)
    example_definitions: list[ExampleDefinition] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistency(self) -> Catalog:
        names = [dataset.name for dataset in self.datasets]
        duplicates = {name for name in names if names.count(name) > 1}
        if duplicates:
            raise ValueError(f"duplicate datasets {sorted(duplicates)}")
        slugs = [segment.slug for segment in self.segments]
        duplicates = {slug for slug in slugs if slugs.count(slug) > 1}
        if duplicates:
            raise ValueError(f"duplicate segments {sorted(duplicates)}")
        known = set(names)
        for dataset in self.datasets:
            for relation in dataset.relations:
                if relation.to not in known:
                    raise ValueError(
                        f"dataset {dataset.name} relates to unknown dataset {relation.to}"
                    )
        for segment in self.segments:
            for name in segment.datasets:
                if name not in known:
                    raise ValueError(f"segment {segment.slug} references unknown dataset {name}")
        return self

    def dataset(self, name: str) -> Dataset | None:
        for dataset in self.datasets:
            if dataset.name == name:
                return dataset
        return None

    def segment(self, slug: str) -> Segment | None:
        for segment in self.segments:
            if segment.slug == slug:
                return segment
        return None

    def datasets_for_purpose(self, purpose: str) -> list[Dataset]:
        return [dataset for dataset in self.datasets if purpose in dataset.purposes]

    def has_column(self, name: str) -> bool:
        return any(dataset.column(name) for dataset in self.datasets)

    # -- agent-facing views (never contain data) ---------------------------------------------

    def describe(
        self,
        *,
        purposes: list[str] | None = None,
        key_column: str | None = None,
        sql_examples: bool = True,
    ) -> dict[str, Any]:
        """Compact description for ``describe_source``: datasets with column roles, segments,
        glossary and examples. ``sql_examples`` is false when the source takes no agent SQL."""
        datasets = self.datasets
        if purposes is not None:
            datasets = [d for d in datasets if set(d.purposes) & set(purposes)]
        return {
            "name": self.name,
            "description": self.description,
            "datasets": [
                {
                    "name": d.name,
                    "description": d.description,
                    "grain": d.grain,
                    "purposes": d.purposes,
                    "time_column": time.name if (time := d.event_time()) else None,
                    "relations": [{"to": r.to, "join_on": r.join_on} for r in d.relations],
                    "columns": [
                        {
                            "name": c.name,
                            "type": c.type,
                            "exportable": c.exportable,
                            "pii": c.pii,
                            **(
                                {"roles": c.roles(key_column).as_dict()}
                                if key_column is not None
                                else {}
                            ),
                        }
                        for c in d.columns
                    ],
                }
                for d in datasets
            ],
            "segments": [
                {
                    "slug": s.slug,
                    "name": s.name,
                    "description": s.description,
                    "datasets": s.datasets,
                }
                for s in self.segments
            ],
            "glossary": [g.model_dump() for g in self.glossary],
            "example_queries": [e.model_dump() for e in self.example_queries]
            if sql_examples
            else [],
            "example_definitions": [e.model_dump() for e in self.example_definitions],
        }

    def describe_dataset(
        self, name: str, *, key_column: str | None = None
    ) -> dict[str, Any] | None:
        dataset = self.dataset(name)
        if dataset is None:
            return None
        described = dataset.model_dump()
        if key_column is not None:
            for column, model in zip(described["columns"], dataset.columns, strict=True):
                column["roles"] = model.roles(key_column).as_dict()
        return {
            **described,
            "segments": [
                {
                    "slug": s.slug,
                    "name": s.name,
                    "description": s.description,
                    "definition": s.definition,
                }
                for s in self.segments
                if not s.datasets or name in s.datasets
            ],
            "example_queries": [e.model_dump() for e in self.example_queries if name in e.query],
        }


def catalog_from_yaml(text: str) -> Catalog:
    data = yaml.safe_load(text) or {}
    if not isinstance(data, dict):
        raise ValueError("catalog YAML must be a mapping")
    return Catalog.model_validate(data)


def catalog_to_yaml(catalog: Catalog) -> str:
    return str(
        yaml.safe_dump(
            catalog.model_dump(exclude_none=True), sort_keys=False, allow_unicode=True, width=100
        )
    )
