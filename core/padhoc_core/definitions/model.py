"""Structured definitions (ADR 0013): what an agent sends instead of SQL.

A definition names fields from the catalog and conditions on them; Padhoc writes the SQL. The
same ``where`` block serves a question (``analyze``) and a list (``preview_query``,
``create_snapshot``, ``save_list``), so a conclusion and the list that follows from it describe
the same people.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    Tag,
    ValidationError,
    WithJsonSchema,
    model_validator,
)

from padhoc_core.errors import QueryRejected

Scalar = str | int | float | bool
Bound = float | str
Duration = Annotated[
    str,
    Field(
        pattern=r"^[1-9][0-9]{0,3}[dwmy]$",
        description="A period up to :asof: 30d, 12w, 6m or 1y",
    ),
]
OPERATORS = ("eq", "ne", "in", "not_in", "gt", "gte", "lt", "lte", "between", "is_null", "within")
COMPARISONS = ("gt", "gte", "lt", "lte")
GRAINS = ("day", "week", "month", "quarter", "year")
_NAME = r"^[a-z_][a-z0-9_]{0,62}$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class FieldCondition(_Strict):
    """A test on one column: exactly one operator."""

    field: str = Field(description="A column of the dataset, or 'dataset.column'")
    eq: Scalar | None = None
    ne: Scalar | None = None
    in_: list[Scalar] | None = Field(default=None, alias="in", max_length=1000)
    not_in: list[Scalar] | None = Field(default=None, max_length=1000)
    gt: Bound | None = None
    gte: Bound | None = None
    lt: Bound | None = None
    lte: Bound | None = None
    between: list[Bound] | None = Field(default=None, min_length=2, max_length=2)
    is_null: bool | None = None
    within: Duration | None = None

    @model_validator(mode="after")
    def _one_operator(self) -> FieldCondition:
        if len(self.given()) != 1:
            raise ValueError(f"a condition on {self.field!r} takes exactly one of {OPERATORS}")
        return self

    def given(self) -> list[str]:
        return [op for op in OPERATORS if getattr(self, "in_" if op == "in" else op) is not None]

    @property
    def operator(self) -> tuple[str, Any]:
        op = self.given()[0]
        return op, getattr(self, "in_" if op == "in" else op)


class SegmentCondition(_Strict):
    """A segment an admin published in the catalog."""

    segment: str


class HasCondition(_Strict):
    """People with (``has``) or without (``has_no``) rows in a related dataset."""

    has: str | None = Field(default=None, description="Related dataset the person must have")
    has_no: str | None = Field(default=None, description="Related dataset the person must lack")
    where: list[Condition] = Field(default_factory=list, max_length=20)
    within: Duration | None = Field(
        default=None, description="Only rows whose time column falls in this period"
    )
    min_count: int | None = Field(default=None, ge=1, le=1_000_000)
    total: str | None = Field(default=None, description="Column of the related dataset to sum")
    gt: float | None = None
    gte: float | None = None
    lt: float | None = None
    lte: float | None = None

    @model_validator(mode="after")
    def _shape(self) -> HasCondition:
        if (self.has is None) == (self.has_no is None):
            raise ValueError("give exactly one of 'has' and 'has_no'")
        comparisons = [op for op in COMPARISONS if getattr(self, op) is not None]
        if self.has_no is not None and (self.min_count or self.total or comparisons):
            raise ValueError("'has_no' takes only 'where' and 'within'")
        if self.total is not None and len(comparisons) != 1:
            raise ValueError("'total' needs exactly one of gt, gte, lt, lte")
        if self.total is None and comparisons:
            raise ValueError("gt, gte, lt and lte compare a 'total'")
        if self.total is not None and self.min_count is not None:
            raise ValueError("use either 'min_count' or 'total'")
        return self

    @property
    def dataset(self) -> str:
        return self.has or self.has_no or ""

    @property
    def comparison(self) -> tuple[str, float] | None:
        for op in COMPARISONS:
            value = getattr(self, op)
            if value is not None:
                return op, float(value)
        return None


class AnyCondition(_Strict):
    """True when at least one of the conditions holds."""

    any: list[Condition] = Field(min_length=1, max_length=20)


class NotCondition(_Strict):
    """True when the condition does not hold."""

    not_: Condition = Field(alias="not")


def _condition_kind(value: Any) -> str | None:
    if isinstance(value, BaseModel):
        value = value.model_dump(by_alias=True, exclude_none=True)
    if not isinstance(value, dict):
        return None
    for key, tag in (
        ("field", "field"),
        ("segment", "segment"),
        ("has", "has"),
        ("has_no", "has"),
        ("any", "any"),
        ("not", "not"),
        ("not_", "not"),
    ):
        if key in value:
            return tag
    return None


CONDITION_HELP = (
    'One of: {"field": "<column or dataset.column>", "<operator>": <value>} with operator eq, ne, '
    'in, not_in, gt, gte, lt, lte, between ([low, high]), is_null (true/false) or within ("30d", '
    '"12w", "6m", "1y" up to :asof); {"segment": "<slug>"}; {"has" or "has_no": "<related '
    'dataset>", "where": [<conditions on its rows>], "within": "180d", "min_count": 2} or with '
    '"total": "<column>" and one of gt, gte, lt, lte; {"any": [<conditions>]}; {"not": <condition>}.'
)

# The schema agents see is one short description instead of the recursive union, which would
# repeat in every tool that takes a definition; validation still uses the full models.
Condition = Annotated[
    Annotated[FieldCondition, Tag("field")]
    | Annotated[SegmentCondition, Tag("segment")]
    | Annotated[HasCondition, Tag("has")]
    | Annotated[AnyCondition, Tag("any")]
    | Annotated[NotCondition, Tag("not")],
    Discriminator(
        _condition_kind,
        custom_error_type="condition_kind",
        custom_error_message="a condition has one of: field, segment, has, has_no, any, not",
    ),
    WithJsonSchema({"type": "object", "description": CONDITION_HELP}),
]


class ListColumn(_Strict):
    """A column computed from a related dataset: a count of its rows or a total."""

    name: str = Field(pattern=_NAME, description="Output column name")
    count: str | None = Field(default=None, description="Related dataset whose rows to count")
    sum: str | None = Field(default=None, description="'dataset.column' to total")
    where: list[Condition] = Field(default_factory=list, max_length=20)
    within: Duration | None = None

    @model_validator(mode="after")
    def _one(self) -> ListColumn:
        if (self.count is None) == (self.sum is None):
            raise ValueError(f"column {self.name!r} takes exactly one of 'count' and 'sum'")
        return self


class OrderBy(_Strict):
    field: str
    desc: bool = False


class ListDefinition(_Strict):
    """Who is on a list and which columns leave with them; or, with ``per: row``, which rows of a
    dataset a file holds (ADR 0016)."""

    per: Literal["person", "row"] = Field(
        default="person",
        description="What one row of the file is: a person (the default; one row per key) or a "
        "row of the dataset, such as an order line (a dataset with counts_rows_by in "
        "describe_source). A file of rows leaves with only the columns listed",
    )
    dataset: str | None = Field(
        default=None,
        description="Dataset with one row per person, or with per row the dataset whose rows "
        "the file holds; default: the only one",
    )
    people: str | None = Field(
        default=None,
        description="per row only: the dataset that holds the key for the rows' people, when "
        "the rows do not hold it; default: the only one related to the dataset",
    )
    where: list[Condition] = Field(default_factory=list, max_length=50)
    columns: list[str | ListColumn] = Field(
        default_factory=list, max_length=50, description="Exportable columns; the key is added"
    )
    order_by: list[OrderBy] = Field(default_factory=list, max_length=5)
    limit: int | None = Field(default=None, ge=1, le=50_000_000)
    holdout: float | None = Field(
        default=None,
        gt=0,
        le=0.5,
        description="Fraction kept off the list, the same people every refresh",
    )
    holdout_seed: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")

    @model_validator(mode="after")
    def _per(self) -> ListDefinition:
        if self.per == "row" and (self.holdout is not None or self.holdout_seed is not None):
            raise ValueError("a holdout keeps people off a list; a file of rows has none")
        if self.per == "person" and self.people is not None:
            raise ValueError("'people' names where the key is for per row; a list has it")
        return self


class QuestionDefinition(_Strict):
    """Totals per group. Every number that comes back describes at least k people."""

    dataset: str | None = Field(
        default=None,
        description="Dataset the question counts in: one with counts_people_by or "
        "counts_rows_by in describe_source; default: the only one",
    )
    where: list[Condition] = Field(default_factory=list, max_length=50)
    measures: list[str] = Field(
        min_length=1,
        max_length=6,
        description="people, <dataset>:count, <column>:sum, <column>:avg",
    )
    by: list[str] = Field(
        default_factory=list,
        max_length=3,
        description="<column>, <column>:<grain> (day, week, month, quarter, year), segment:<slug>",
    )


HasCondition.model_rebuild()
AnyCondition.model_rebuild()
NotCondition.model_rebuild()
ListColumn.model_rebuild()
ListDefinition.model_rebuild()
QuestionDefinition.model_rebuild()

DefinitionKind = Literal["list", "question"]


def parse_list(data: Any) -> ListDefinition:
    return _parse(ListDefinition, data)


def parse_question(data: Any) -> QuestionDefinition:
    return _parse(QuestionDefinition, data)


def _parse[M: BaseModel](model: type[M], data: Any) -> M:
    if isinstance(data, model):
        return data
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        problems = [
            {
                "code": "invalid_definition",
                "message": f"{_location(error['loc'])}: {error['msg']}",
            }
            for error in exc.errors()[:10]
        ]
        raise QueryRejected(
            problems[0]["message"]
            if len(problems) == 1
            else f"{len(problems)} problems: " + "; ".join(p["message"] for p in problems[:3]),
            details={"problems": problems},
        ) from exc


def _location(loc: tuple[Any, ...]) -> str:
    parts = [str(part) for part in loc if part not in ("field", "segment", "has", "any", "not")]
    return ".".join(parts) or "definition"


def dump(definition: BaseModel) -> dict[str, Any]:
    """The canonical stored form: aliases, no empty fields."""
    return definition.model_dump(
        mode="json", by_alias=True, exclude_none=True, exclude_defaults=True
    )
