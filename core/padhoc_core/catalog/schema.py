"""Catalog data model.

A catalog describes the views of one source template: datasets, columns, relations, named
segments, a glossary and examples. The same document is what ``describe_source`` shows the
agent, what the SQL validator enforces and what structured definitions are checked against
(ADR 0013): every column has roles, which say whether an agent may filter on it, group by it
or total it. What is not in the catalog does not exist for the agent.
"""

from __future__ import annotations

import re
from itertools import pairwise
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from padhoc_core.catalog.roles import TEMPORAL_TYPES, ColumnRoles, column_roles

_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

ColumnType = Literal["text", "integer", "number", "boolean", "timestamp", "date", "json", "other"]
Measure = Literal["sum", "avg"]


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

    def roles(
        self, key_column: str, person_column: str | None = None, row_column: str | None = None
    ) -> ColumnRoles:
        """What a definition may do with this column. Ask a dataset (``Dataset.roles``): it
        knows its own person and row column."""
        return column_roles(self, key_column, person_column, row_column)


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
    person_column: str | None = Field(
        default=None,
        description="Who a row is about: the column every person has, such as a customer id. "
        "Questions count people by it, so people without a key count too (ADR 0015). Default: "
        "the source's key column",
    )
    row_column: str | None = Field(
        default=None,
        description="In a dataset with many rows per person, such as order lines: the column "
        "that tells rows apart, such as a line id. A row that names no person then counts as "
        "one person in a question instead of being left out, and a dataset without any person "
        "can be asked about (ADR 0015). One buyer's rows share an order id: prefer that",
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
        for field_name in ("person_column", "row_column"):
            named = getattr(self, field_name)
            if named and self.column(named) is None:
                raise ValueError(f"dataset {self.name}: {field_name} {named!r} is unknown")
        if self.row_column and self.row_column == self.person_column:
            raise ValueError(
                f"dataset {self.name}: row_column and person_column are both "
                f"{self.row_column!r}; name the person column only"
            )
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

    def roles(self, column: Column, key_column: str) -> ColumnRoles:
        return column.roles(key_column, self.person_column, self.row_column)

    def counts_people_by(self, key_column: str) -> str | None:
        """The column that tells people apart in a question rooted here: the person column, or
        the source's key when the dataset holds it. ``None``: no row here names a person."""
        if self.person_column:
            return self.person_column
        return key_column if self.column(key_column) else None

    def answers_questions(self, key_column: str) -> bool:
        """A question needs something to count by: people, or rows that stand in for them."""
        return self.counts_people_by(key_column) is not None or self.row_column is not None

    def counted(self, key_column: str) -> dict[str, str | None]:
        """What an agent reads about who a question counts here. ``counts_rows_by`` is only
        there for a dataset with many rows per person."""
        described = {"counts_people_by": self.counts_people_by(key_column)}
        if self.row_column:
            described["counts_rows_by"] = self.row_column
        return described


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
                    **(d.counted(key_column) if key_column is not None else {}),
                    "relations": [{"to": r.to, "join_on": r.join_on} for r in d.relations],
                    "columns": [
                        {
                            "name": c.name,
                            "type": c.type,
                            "exportable": c.exportable,
                            "pii": c.pii,
                            **(
                                {"roles": d.roles(c, key_column).as_dict()}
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
            described.update(dataset.counted(key_column))
            for column, model in zip(described["columns"], dataset.columns, strict=True):
                column["roles"] = dataset.roles(model, key_column).as_dict()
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
