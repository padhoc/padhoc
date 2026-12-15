"""A list definition to one SELECT that returns the key and the columns that leave.

A list holds only people with a key: a dataset that counts people by a person column (ADR 0015)
may hold people without one, and a row without a key cannot leave in a file, nor can a count
of such rows be protected here, where a person is known by their key alone.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from padhoc_core.catalog.schema import Catalog
from padhoc_core.definitions.conditions import Compiler, Scope
from padhoc_core.definitions.model import ListColumn, ListDefinition
from padhoc_core.definitions.sqltext import Dialect

if TYPE_CHECKING:
    from padhoc_core.definitions.rows import RowFile

HOLDOUT_BUCKETS = 10_000
DEFAULT_HOLDOUT_SEED = "padhoc"


@dataclass(frozen=True, slots=True)
class CompiledList:
    sql: str
    dataset: str
    columns: list[str]  # the columns that leave
    holdout: float | None
    holdout_seed: str
    rows: RowFile | None = None  # a file of rows (ADR 0016); None for a list of people


def compile_list(
    catalog: Catalog,
    definition: ListDefinition,
    *,
    purpose: str,
    key_column: str,
    dialect: Dialect,
) -> CompiledList:
    """Raises ``QueryRejected`` listing every problem. The SQL still contains ``:asof`` and
    ``{{segment:…}}`` macros: the validator resolves them like it does for agent SQL."""
    compiler = Compiler(catalog, purpose, key_column, dialect)
    root = compiler.root(definition.dataset)
    if root is None:
        compiler.raise_problems()
        raise AssertionError("unreachable")
    scope = Scope(root, root.name)
    where = [f"{root.name}.{key_column} IS NOT NULL"]
    where += compiler.conditions(definition.where, scope, root=root)

    outputs = [f"{root.name}.{key_column}"]
    names = [key_column]
    for item in definition.columns:
        if isinstance(item, ListColumn):
            sql = _computed(compiler, scope, item, names)
            if sql:
                outputs.append(sql)
                names.append(item.name)
            continue
        if item == key_column or item in names:
            continue
        if "." in item:
            compiler.fail(
                "other_dataset",
                f"{item!r} is on a related dataset",
                "add a column with 'count' or 'sum' to carry related data",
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

    order: list[str] = []
    for entry in definition.order_by:
        direction = " DESC" if entry.desc else ""
        if entry.field in names:
            order.append(f"{entry.field}{direction}")
            continue
        column = compiler.column(root, entry.field)
        if column is None:
            continue
        roles = root.roles(column, key_column)
        if not roles.filter_values:
            compiler.fail("not_orderable", f"{root.name}.{entry.field} cannot order a list")
            continue
        order.append(f"{root.name}.{entry.field}{direction}")
    if order or definition.limit is not None:
        order.append(f"{root.name}.{key_column}")  # a stable order makes LIMIT reproducible

    compiler.raise_problems()
    sql = f"SELECT {', '.join(outputs)} FROM {root.name}"
    sql += " WHERE " + " AND ".join(where)
    if order:
        sql += " ORDER BY " + ", ".join(order)
    if definition.limit is not None:
        sql += f" LIMIT {definition.limit}"
    return CompiledList(
        sql=sql,
        dataset=root.name,
        columns=names,
        holdout=definition.holdout,
        holdout_seed=definition.holdout_seed or DEFAULT_HOLDOUT_SEED,
    )


def _computed(compiler: Compiler, scope: Scope, item: ListColumn, names: list[str]) -> str:
    if item.name in names or scope.dataset.column(item.name) is not None:
        compiler.fail(
            "duplicate_output",
            f"column name {item.name!r} is taken",
            "choose a name that is not a column of the dataset",
        )
        return ""
    ref = item.count if item.count is not None else (item.sum or "")
    dataset_name = ref if item.count is not None else ref.rsplit(".", 1)[0]
    if item.sum is not None and "." not in item.sum:
        compiler.fail("bad_reference", f"'sum' takes 'dataset.column', got {item.sum!r}")
        return ""
    related = compiler.related(scope.dataset, dataset_name)
    if related is None:
        return ""
    alias = compiler.alias()
    body = compiler.related_body(related, scope, alias, item.where, item.within)
    if body is None:
        return ""
    if item.count is not None:
        return f"(SELECT COUNT(*) {body}) AS {item.name}"
    column = compiler.total_column(related.dataset, ref, role="export")
    if column is None:
        return ""
    return f"(SELECT COALESCE(SUM({alias}.{column.name}), 0) {body}) AS {item.name}"


def wrap_holdout(
    resolved: str, *, key_column: str, fraction: float, seed: str, dialect: Dialect
) -> str:
    """Keep a fixed share of people off the list: a hash of seed and key decides, so the same
    people are held out on every refresh, and a smaller fraction holds out a subset. Applied
    after validation, because the validator rightly refuses to compare a key with a value."""
    threshold = round(fraction * HOLDOUT_BUCKETS)
    bucket = dialect.record_key(f"padhoc_list.{key_column}", f"holdout:{seed}:")
    return (
        f"SELECT * FROM ({resolved}) AS padhoc_list "
        f"WHERE {bucket} % {HOLDOUT_BUCKETS} >= {threshold}"
    )
