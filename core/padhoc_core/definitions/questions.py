"""A question to one aggregate SELECT whose every cell carries what protection needs.

The query works in four steps, so joins never double-count and every number knows how many
people stand behind it:

1. ``people``: the person dataset after its conditions, with root dimensions and values.
2. ``base``: joined to at most one related dataset, one row per related row.
3. ``per_person``: one row per person and cell, with that person's contribution.
4. the cells: people, the cell key (sum of the people's record keys), totals, and the largest
   contributions, which the dominance rule and the noise need (``padhoc_core.disclosure``).

Who is one person is the root dataset's person column when the catalog names one, and the
source's key otherwise (ADR 0015). A question only counts, so it does not need the key a file
leaves with: with a person column, people without a key are counted too. A dataset may hold
many rows per person (order lines): what a person adds to a cell is the sum of their rows.
When the catalog names a row column, a row that names no person counts as one person of its
own; without one such rows are left out, because nothing protects a number about people who
cannot be told apart.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import pairwise

from padhoc_core.catalog.roles import NUMERIC_TYPES, TEMPORAL_TYPES
from padhoc_core.catalog.schema import Catalog, Column, Dataset
from padhoc_core.definitions.conditions import Compiler, Related, Scope
from padhoc_core.definitions.counting import counted_in
from padhoc_core.definitions.model import GRAINS, FieldCondition, QuestionDefinition
from padhoc_core.definitions.sqltext import CELL_KEY_MODULUS, Dialect

# Stands for the table a dimension reads from until the compiler knows which one it is.
QUALIFIER = "__table__"


@dataclass(frozen=True, slots=True)
class Dimension:
    name: str  # output name in the cells
    ref: str
    kind: str  # column, grain, bucket, segment
    grain: str | None = None
    buckets: tuple[float, ...] | None = None


@dataclass(frozen=True, slots=True)
class MeasureSpec:
    name: str
    ref: str
    kind: str  # people, rows, sum, avg
    value: int | None = None  # index of the value column for sum and avg


@dataclass(slots=True)
class CompiledQuestion:
    sql: str
    dataset: str
    related: str | None
    dimensions: list[Dimension]
    measures: list[MeasureSpec]
    values: list[str] = field(default_factory=list)  # value columns, by index
    # The root's columns that tell the counted apart: the person, then the row that stands in.
    counted_by: list[str] = field(default_factory=list)


def output_name(ref: str) -> str:
    return ref.replace(".", "_").replace(":", "_")


def compile_question(
    catalog: Catalog,
    question: QuestionDefinition,
    *,
    purpose: str,
    key_column: str,
    dialect: Dialect,
    salt: str,
) -> CompiledQuestion:
    """Raises ``QueryRejected`` listing every problem. ``salt`` makes the record keys; the SQL
    holds it, so it is run but never shown to the agent."""
    compiler = Compiler(catalog, purpose, key_column, dialect)
    root = compiler.root(question.dataset, question=True)
    if root is None:
        compiler.raise_problems()
        raise AssertionError("unreachable")
    counted = counted_in(root, key_column, dialect)

    related_names = {ref.split(".", 1)[0] for ref in question.by if _on_related(ref)}
    related_names |= {
        m.split(":", 1)[0].split(".", 1)[0] for m in question.measures if _measure_on_related(m)
    }
    related_names.discard(root.name)
    related: Related | None = None
    if len(related_names) > 1:
        compiler.fail(
            "too_many_datasets",
            f"a question can use one related dataset, got {', '.join(sorted(related_names))}",
            "ask one question per related dataset",
        )
        compiler.raise_problems()
    elif related_names and root.row_column:
        # Joining would repeat each of a person's rows for every related row.
        compiler.fail(
            "many_rows_per_person",
            f"{root.name} has many rows per person, so a question about it cannot use "
            f"{related_names.pop()}",
            f"ask about {root.name} alone, or start from the dataset with one row per person",
        )
        compiler.raise_problems()
    elif related_names:
        related = compiler.related(root, related_names.pop())

    # Top-level conditions on the related dataset filter its rows; the rest filter people.
    root_where = []
    row_where = []
    for item in question.where:
        if (
            isinstance(item, FieldCondition)
            and related
            and _prefix(item.field) == related.dataset.name
        ):
            row_where.append(item)
        else:
            root_where.append(item)
    root_scope = Scope(root, root.name)
    people_where = [counted.present]
    people_where += compiler.conditions(root_where, root_scope, root=root)
    rows_where = compiler.conditions(row_where, Scope(related.dataset, "r")) if related else []

    people = [
        f"{counted.key} AS __key",
        f"{dialect.record_key(counted.record, salt)} AS __rk",
    ]
    base = ["p.__key", "p.__rk"]
    if related:
        people.append(f"{root.name}.{related.root_column} AS __join")
        base.append(f"r.{related.related_column} AS __rel")
    dimensions: list[Dimension] = []
    related_dimensions = False
    for index, ref in enumerate(question.by):
        dimension, expression, on_root = _dimension(compiler, root, related, ref, key_column)
        if dimension is None:
            continue
        dimensions.append(dimension)
        alias = f"__d{index}"
        # ``replace``, not ``format``: segment macros are written with braces.
        if on_root:
            people.append(f"{expression.replace(QUALIFIER, root.name)} AS {alias}")
            base.append(f"p.{alias}")
        else:
            related_dimensions = True
            base.append(f"{expression.replace(QUALIFIER, 'r')} AS {alias}")

    measures: list[MeasureSpec] = []
    values: list[str] = []
    caps: list[float | None] = []
    for ref in question.measures:
        spec = _measure(compiler, root, related, ref, key_column, values, caps, people, base)
        if spec is not None and all(m.name != spec.name for m in measures):
            measures.append(spec)
    compiler.raise_problems()

    dims = [f"__d{i}" for i, _ in enumerate(question.by)]
    group = ", ".join(dims)
    partition = f"PARTITION BY {group} " if dims else ""
    sql = "WITH people AS (SELECT " + ", ".join(people) + f" FROM {root.name}"
    sql += " WHERE " + " AND ".join(people_where)
    sql += "), base AS (SELECT " + ", ".join(base) + " FROM people AS p"
    if related:
        # A related dataset that only feeds measures keeps people without related rows (they
        # count, with zero rows); related dimensions or row conditions need a related row.
        join = "JOIN" if related_dimensions or rows_where else "LEFT JOIN"
        sql += f" {join} {related.dataset.name} AS r ON r.{related.related_column} = p.__join"
        if rows_where:
            sql += " WHERE " + " AND ".join(rows_where)
    # A person's record key repeats on each of their rows, like their own values below.
    per_person = ["__key", *dims, "MAX(__rk) AS __rk"]
    per_person.append("COUNT(__rel) AS __rows" if related else "COUNT(*) AS __rows")
    root_prefix = f"{root.name}."
    for index, source in enumerate(values):
        if related and source.startswith(root_prefix):
            # A person's own value repeats on each of their related rows: take it once.
            per_person += [
                f"MAX(__v{index}) AS __v{index}",
                f"MAX(CASE WHEN __v{index} IS NULL THEN 0 ELSE 1 END) AS __n{index}",
            ]
        else:
            per_person += [f"SUM(__v{index}) AS __v{index}", f"COUNT(__v{index}) AS __n{index}"]
    sql += "), per_person AS (SELECT " + ", ".join(per_person) + " FROM base GROUP BY __key"
    sql += (", " + group if dims else "") + ")"
    clipped = ["__key", *dims, "__rows", "__rk"]
    # Ranks pick the two largest contributions; ties do not change their sum, so no tie-break.
    clipped.append(f"ROW_NUMBER() OVER ({partition}ORDER BY __rows DESC) AS __rr")
    for index, cap in enumerate(caps):
        value = f"__v{index}"
        if cap is not None:
            limit = dialect.number(cap)
            value = f"LEAST(GREATEST(__v{index}, -{limit}), {limit})"
        clipped += [
            f"{value} AS __v{index}",
            f"__n{index}",
            f"ROW_NUMBER() OVER ({partition}ORDER BY ABS(COALESCE({value}, 0)) DESC) AS __r{index}",
        ]
    sql += ", clipped AS (SELECT " + ", ".join(clipped) + " FROM per_person)"
    cells = [*dims, "COUNT(*) AS __people", f"SUM(__rk) % {CELL_KEY_MODULUS} AS __ck"]
    cells += [
        "SUM(__rows) AS __rows_sum",
        "MAX(__rows) AS __rows_top1",
        "SUM(CASE WHEN __rr <= 2 THEN __rows ELSE 0 END) AS __rows_top2",
    ]
    for index, _ in enumerate(values):
        cells += [
            f"SUM(__v{index}) AS __s{index}",
            f"SUM(ABS(__v{index})) AS __a{index}",
            f"MAX(ABS(__v{index})) AS __m{index}",
            f"SUM(CASE WHEN __r{index} <= 2 THEN ABS(__v{index}) ELSE 0 END) AS __t{index}",
            f"SUM(__n{index}) AS __n{index}",
        ]
    sql += " SELECT " + ", ".join(cells) + " FROM clipped"
    if dims:
        sql += " GROUP BY " + group
    return CompiledQuestion(
        sql=sql,
        dataset=root.name,
        related=related.dataset.name if related else None,
        dimensions=dimensions,
        measures=measures,
        values=values,
        counted_by=counted.columns,
    )


def _prefix(ref: str) -> str:
    return ref.split(".", 1)[0] if "." in ref else ""


def _on_related(ref: str) -> bool:
    return not ref.startswith("segment:") and "." in ref.split(":", 1)[0]


def _measure_on_related(ref: str) -> bool:
    head, _, kind = ref.partition(":")
    return "." in head or kind == "count"


def _dimension(
    compiler: Compiler, root: Dataset, related: Related | None, ref: str, key_column: str
) -> tuple[Dimension | None, str, bool]:
    """(dimension, expression with ``QUALIFIER`` for the table, whether it is on the root)."""
    name = output_name(ref)
    if ref.startswith("segment:"):
        slug = ref.split(":", 1)[1]
        segment = compiler.catalog.segment(slug)
        if segment is None or (segment.datasets and root.name not in segment.datasets):
            compiler.fail("unknown_segment", f"no segment {slug!r} applies to {root.name}")
            return None, "", True
        return Dimension(name, ref, "segment"), "({{segment:" + slug + "}})", True
    head, _, grain = ref.partition(":")
    dataset, on_root = root, True
    if "." in head:
        prefix, head = head.split(".", 1)
        if prefix != root.name:
            if related is None or prefix != related.dataset.name:
                compiler.fail("other_dataset", f"{ref!r} is not on a dataset of this question")
                return None, "", True
            dataset, on_root = related.dataset, False
    column = compiler.column(dataset, head)
    if column is None:
        return None, "", True
    if not dataset.roles(column, key_column).group_by:
        compiler.fail(
            "not_groupable",
            f"{dataset.name}.{head} cannot be a dimension",
            "group by enumerations, dates, segments or bucketed numbers",
        )
        return None, "", True
    if grain:
        if column.type not in TEMPORAL_TYPES or grain not in GRAINS:
            compiler.fail("bad_grain", f"{ref!r}: grains ({', '.join(GRAINS)}) apply to dates")
            return None, "", True
        expression = compiler.dialect.truncate(grain, f"{QUALIFIER}.{head}")
        return Dimension(name, ref, "grain", grain=grain), expression, on_root
    if column.type in TEMPORAL_TYPES:
        compiler.fail("grain_required", f"{ref!r} is a date: add a grain, e.g. {ref}:month")
        return None, "", True
    if column.buckets:
        return (
            Dimension(name, ref, "bucket", buckets=tuple(column.buckets)),
            _bucket_case(compiler, column, f"{QUALIFIER}.{head}"),
            on_root,
        )
    return Dimension(name, ref, "column"), f"{QUALIFIER}.{head}", on_root


def _bucket_case(compiler: Compiler, column: Column, expression: str) -> str:
    bounds = column.buckets or []
    labels = bucket_labels(bounds)
    parts = [f"CASE WHEN {expression} IS NULL THEN NULL"]
    for bound, label in zip(bounds, labels, strict=False):
        parts.append(
            f"WHEN {expression} < {compiler.dialect.number(bound)} "
            f"THEN {compiler.dialect.string(label)}"
        )
    parts.append(f"ELSE {compiler.dialect.string(labels[-1])} END")
    return " ".join(parts)


def bucket_labels(bounds: list[float]) -> list[str]:
    def text(value: float) -> str:
        return str(int(value)) if float(value).is_integer() else str(value)

    labels = [f"under {text(bounds[0])}"]
    labels += [f"{text(a)} to under {text(b)}" for a, b in pairwise(bounds)]
    labels.append(f"{text(bounds[-1])} and over")
    return labels


def _measure(
    compiler: Compiler,
    root: Dataset,
    related: Related | None,
    ref: str,
    key_column: str,
    values: list[str],
    caps: list[float | None],
    people: list[str],
    base: list[str],
) -> MeasureSpec | None:
    if ref == "people":
        return MeasureSpec("people", ref, "people")
    head, _, kind = ref.partition(":")
    if kind == "count":
        # The root's own rows only where they are not people: counting people twice, under
        # two names with their own noise, would tell more than either number.
        own_rows = related is None and head == root.name and root.row_column is not None
        if not own_rows and (related is None or head != related.dataset.name):
            compiler.fail("bad_measure", f"{ref!r}: count rows of a related dataset; use 'people'")
            return None
        return MeasureSpec(output_name(ref), ref, "rows")
    if kind not in ("sum", "avg"):
        compiler.fail(
            "bad_measure",
            f"{ref!r} is not a measure",
            "use people, <dataset>:count, <column>:sum or <column>:avg",
        )
        return None
    dataset, on_root, name = root, True, head
    if "." in head:
        prefix, name = head.split(".", 1)
        if prefix != root.name:
            if related is None or prefix != related.dataset.name:
                compiler.fail("other_dataset", f"{ref!r} is not on a dataset of this question")
                return None
            dataset, on_root = related.dataset, False
    column = compiler.column(dataset, name)
    if column is None:
        return None
    if column.type not in NUMERIC_TYPES or kind not in dataset.roles(column, key_column).measures:
        compiler.fail(
            "not_a_measure",
            f"{dataset.name}.{name} cannot be totalled with {kind}",
            "the catalog lists the measures of each column",
        )
        return None
    source = f"{dataset.name}.{name}"
    if source not in values:
        index = len(values)
        values.append(source)
        caps.append(column.cap)
        if on_root:
            people.append(f"{root.name}.{name} AS __v{index}")
            base.append(f"p.__v{index}")
        else:
            base.append(f"r.{name} AS __v{index}")
    return MeasureSpec(output_name(ref), ref, kind, value=values.index(source))
