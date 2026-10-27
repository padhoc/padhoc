"""Catalog data model.

A catalog describes the views of one source template: datasets, columns, relations, named
segments, a glossary and example queries. The same document is what ``describe_source``
shows the agent and what the SQL validator enforces. What is not in the catalog does not
exist for the agent.
"""

from __future__ import annotations

import re
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

ColumnType = Literal["text", "integer", "number", "boolean", "timestamp", "date", "json", "other"]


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

    @field_validator("name")
    @classmethod
    def _ident(cls, value: str) -> str:
        if not _IDENT.match(value):
            raise ValueError(f"column name {value!r} must be a lowercase identifier")
        return value


class Relation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to: str
    join_on: str = Field(
        description="Join expression or shared column, e.g. 'fan_id' or 'm.fan_id = o.fan_id'"
    )
    description: str = ""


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
        return self

    def column(self, name: str) -> Column | None:
        for column in self.columns:
            if column.name == name:
                return column
        return None

    @property
    def exportable_columns(self) -> list[Column]:
        return [column for column in self.columns if column.exportable]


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


class Catalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = ""
    description: str = ""
    datasets: list[Dataset] = Field(default_factory=list)
    segments: list[Segment] = Field(default_factory=list)
    glossary: list[GlossaryEntry] = Field(default_factory=list)
    example_queries: list[ExampleQuery] = Field(default_factory=list)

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

    def describe(self, *, purposes: list[str] | None = None) -> dict[str, Any]:
        """Compact description for ``describe_source``: datasets, segments, glossary, examples."""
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
                    "columns": [
                        {"name": c.name, "type": c.type, "exportable": c.exportable, "pii": c.pii}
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
            "example_queries": [e.model_dump() for e in self.example_queries],
        }

    def describe_dataset(self, name: str) -> dict[str, Any] | None:
        dataset = self.dataset(name)
        if dataset is None:
            return None
        return {
            **dataset.model_dump(),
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
