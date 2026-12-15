"""Structural SQL validation: the second lock next to the read-only database role.

The agent writes ordinary SQL. The rules live around it, not in a custom language:

1. Exactly one ``SELECT`` (CTEs and subqueries allowed; no ``UNION`` anywhere, no ``INTO``, no locks,
   no column alias lists: every check follows columns by name).
2. Every table is a dataset of the catalog, in the views schema; unknown names are rejected.
3. Every dataset used is released for the requested purpose.
4. The key column is in the output; every output column is marked exportable.
5. No non-deterministic functions. ``now()``, ``CURRENT_TIMESTAMP`` and the ``:asof``
   parameter all become one literal that Padhoc fills in and records, so the query can be
   replayed exactly.
6. ``{{segment:slug}}`` macros expand server-side from the catalog.
7. Sensitive columns (PII, and e-mail or phone keys) are not compared with values the agent
   chose, so a count cannot answer a question about one person (``sqlsensitive``).
8. Only functions on the allow-list (``sqlfunctions``); admin segments are exempt.

SQL that Padhoc compiled from a structured question (ADR 0013) is checked in aggregate mode:
the same rules, except that the output is totals rather than the key and exportable columns.

The validator returns a rewritten, fully-qualified query and the datasets and output columns
it uses. Anything it does not understand is rejected with a readable explanation.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from padhoc_core.catalog.schema import Catalog, Dataset
from padhoc_core.errors import QueryRejected
from padhoc_core.sqlfunctions import disallowed_functions
from padhoc_core.sqlsensitive import check_sensitive

DIALECT = "postgres"
# Source type -> sqlglot dialect. The agent writes, and the source runs, SQL in this dialect.
DIALECTS: dict[str, str] = {"postgres": "postgres", "trino": "trino"}
SEGMENT_RE = re.compile(r"\{\{\s*segment\s*:\s*([A-Za-z0-9_]+)\s*\}\}")
SEGMENT_PLACEHOLDER = "__padhoc_segment_{}"
# Key types whose values identify a person outside the database.
SENSITIVE_KEY_TYPES = frozenset({"email", "phone"})

# Functions that make a query non-reproducible or reach outside the data.
FORBIDDEN_FUNCTIONS = frozenset(
    {
        "random",
        "setseed",
        "gen_random_uuid",
        "uuid_generate_v1",
        "uuid_generate_v4",
        "gen_random_bytes",
        "now",
        "clock_timestamp",
        "statement_timestamp",
        "transaction_timestamp",
        "timeofday",
        "localtimestamp",
        "localtime",
        "pg_sleep",
        "pg_sleep_for",
        "pg_sleep_until",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_stat_file",
        "lo_import",
        "lo_export",
        "lo_get",
        "dblink",
        "dblink_connect",
        "dblink_exec",
        "nextval",
        "setval",
        "currval",
        "lastval",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "pg_notify",
        "set_config",
        "current_setting",
        "query_to_xml",
        "table_to_xml",
        "pg_advisory_lock",
        "pg_try_advisory_lock",
        "txid_current",
        "pg_backend_pid",
        "inet_client_addr",
        "inet_server_addr",
        "version",
        "pg_current_wal_lsn",
        "to_regclass",
        "pg_get_viewdef",
        "pg_get_functiondef",
        # Trino
        "rand",
        "uuid",
        "shuffle",
        "current_time",
        "current_timezone",
    }
)

FORBIDDEN_NODE_TYPES: tuple[type[exp.Expression], ...] = (
    exp.Into,
    exp.Lock,
    exp.Rand,
    exp.Uuid,
    exp.CurrentTime,
    exp.Command,
    exp.Transaction,
    exp.Commit,
    exp.Rollback,
    exp.Set,
    exp.Copy,
    exp.Values,
)


def _cte_in_scope(table: exp.Table) -> bool:
    """Whether an unqualified name refers to a CTE where it stands, as Postgres scopes them: a
    WITH is seen by its own query and everything inside it, a CTE's body sees only the CTEs
    declared before it (under WITH RECURSIVE all of them), and a WITH inside one subquery is
    invisible to its siblings. Anything else is a real table and must be a dataset."""
    ancestors: list[exp.Expr] = []
    node = table.parent
    while node is not None:
        ancestors.append(node)
        node = node.parent
    on_path = {id(n) for n in ancestors}
    for node in ancestors:
        with_ = node.args.get("with_")
        if not isinstance(with_, exp.With):
            continue
        ctes = list(with_.expressions)
        inside = next((i for i, cte in enumerate(ctes) if id(cte) in on_path), None)
        visible = ctes if inside is None or with_.args.get("recursive") else ctes[:inside]
        if any(cte.alias_or_name == table.name for cte in visible):
            return True
    return False


@dataclass(slots=True)
class ValidatedQuery:
    original: str
    resolved: str
    datasets: list[str]
    output_columns: list[str]
    asof: datetime
    segments_used: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    sensitive_columns: list[str] = field(default_factory=list)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.resolved.encode("utf-8")).hexdigest()


@dataclass(slots=True)
class _Problem:
    code: str
    message: str
    hint: str | None = None


class _Checker:
    def __init__(
        self,
        catalog: Catalog,
        *,
        views_schema: str,
        purpose: str,
        key_column: str,
        asof: datetime,
        dialect: str = DIALECT,
        aggregate: bool = False,
        hidden_outputs: frozenset[str] = frozenset(),
    ) -> None:
        self.dialect = dialect
        self.catalog = catalog
        self.views_schema = views_schema
        self.purpose = purpose
        self.key_column = key_column
        self.asof = asof
        self.aggregate = aggregate
        self.hidden_outputs = hidden_outputs
        self.problems: list[_Problem] = []
        self.warnings: list[str] = []
        self.datasets_used: set[str] = set()
        self.segments_used: list[str] = []
        self.segment_trees: dict[str, exp.Expr] = {}

    # -- helpers -------------------------------------------------------------------------------

    def fail(self, code: str, message: str, hint: str | None = None) -> None:
        self.problems.append(_Problem(code, message, hint))

    def expand_segments(self, sql: str) -> str:
        """Replace each macro with a placeholder column; ``insert_segments`` puts the parsed
        definitions in after the agent's own SQL has been checked for sensitive columns."""

        def replace(match: re.Match[str]) -> str:
            slug = match.group(1)
            segment = self.catalog.segment(slug)
            if segment is None:
                known = ", ".join(s.slug for s in self.catalog.segments) or "none"
                self.fail(
                    "unknown_segment",
                    f"segment {slug!r} is not in the catalog",
                    f"known segments: {known}",
                )
                return "TRUE"
            if SEGMENT_RE.search(segment.definition):
                self.fail("nested_segment", "segments may not reference other segments")
                return "TRUE"
            try:
                definition = sqlglot.parse_one(segment.definition, read=self.dialect)
            except ParseError as exc:
                self.fail("parse_error", f"segment {slug!r} could not be parsed: {exc}")
                return "TRUE"
            placeholder = SEGMENT_PLACEHOLDER.format(len(self.segment_trees))
            self.segment_trees[placeholder] = definition
            self.segments_used.append(slug)
            return placeholder

        return SEGMENT_RE.sub(replace, sql)

    def insert_segments(self, tree: exp.Expression) -> exp.Expression:
        def transform(node: exp.Expression) -> exp.Expression:
            if isinstance(node, exp.Column) and not node.table and node.name in self.segment_trees:
                return exp.Paren(this=self.segment_trees[node.name].copy())
            return node

        return tree.transform(transform)

    def asof_literal(self, *, as_date: bool = False) -> exp.Expression:
        if self.dialect == "trino":
            # Trino casts 'YYYY-MM-DD HH:MM:SS.ffffff UTC', not ISO 8601 with a 'T'.
            text = self.asof.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S.%f") + " UTC"
            if as_date:
                text = self.asof.astimezone(UTC).date().isoformat()
        else:
            text = self.asof.isoformat()
        target = exp.DataType.build("date" if as_date else "timestamptz", dialect=self.dialect)
        return exp.Cast(this=exp.Literal.string(text), to=target)

    # -- passes --------------------------------------------------------------------------------

    def parse(self, sql: str) -> exp.Select | None:
        try:
            statements = [s for s in sqlglot.parse(sql, read=self.dialect) if s is not None]
        except ParseError as exc:
            self.fail("parse_error", f"could not parse SQL: {exc}")
            return None
        if len(statements) != 1:
            self.fail(
                "single_statement", f"exactly one statement is allowed, got {len(statements)}"
            )
            return None
        statement = statements[0]
        if isinstance(statement, exp.SetOperation):
            self.fail(
                "set_operation",
                "UNION/INTERSECT/EXCEPT are not supported in v1",
                "combine conditions with OR, or use a CTE",
            )
            return None
        if not isinstance(statement, exp.Select):
            self.fail(
                "not_a_select",
                f"only SELECT statements are allowed, got {type(statement).__name__.upper()}",
            )
            return None
        return statement

    def check_forbidden(self, tree: exp.Expression) -> None:
        for node in tree.walk():
            if isinstance(node, exp.SetOperation):
                # Anywhere, not only on top: the output checks follow one SELECT per scope, and
                # a UNION in a subquery carried a non-exportable column out unchecked.
                self.fail(
                    "set_operation",
                    "UNION/INTERSECT/EXCEPT are not supported in v1",
                    "combine conditions with OR, or use a CTE",
                )
            elif isinstance(node, FORBIDDEN_NODE_TYPES):
                label = node.sql(dialect=self.dialect)[:60]
                if isinstance(node, exp.Rand | exp.Uuid):
                    self.fail(
                        "non_deterministic",
                        f"{label} is not deterministic",
                        "snapshots must be reproducible",
                    )
                elif isinstance(node, exp.Into | exp.Lock | exp.Copy):
                    self.fail("forbidden_clause", f"{label} is not allowed")
                else:
                    self.fail("forbidden_clause", f"{type(node).__name__} is not allowed")
            elif isinstance(node, exp.Anonymous):
                name = str(node.name).lower()
                if name in FORBIDDEN_FUNCTIONS:
                    self.fail(
                        "forbidden_function",
                        f"{name}() is not allowed",
                        "use :asof for the current time",
                    )
            elif isinstance(node, exp.Func) and not isinstance(node, exp.Anonymous):
                sql_name = node.sql_name().lower() if hasattr(node, "sql_name") else ""
                if sql_name in FORBIDDEN_FUNCTIONS and not isinstance(
                    node, exp.CurrentTimestamp | exp.CurrentDate
                ):
                    self.fail("forbidden_function", f"{sql_name}() is not allowed")
            elif isinstance(node, exp.Placeholder | exp.Parameter):
                name = str(node.name).lower()
                if name != "asof":
                    self.fail(
                        "unknown_parameter", f"unknown parameter :{name}", "only :asof is available"
                    )

    def check_alias_lists(self, tree: exp.Expression) -> None:
        """``WITH c(x) AS (…)``, ``(…) AS t(x)`` and ``FROM d AS t(x)`` rename columns by
        position. The checks for exportable and sensitive columns follow names, so a rename
        like that would carry the key into a comparison, or a first name out under the name
        of an exportable column. Named with ``AS`` inside the query, the same columns are
        followed."""
        for alias in tree.find_all(exp.TableAlias):
            if alias.args.get("columns"):
                self.fail(
                    "column_alias_list",
                    f"{alias.sql(dialect=self.dialect)[:60]} renames columns by position",
                    "name the columns with AS inside the CTE or subquery",
                )

    def check_key_output(self, tree: exp.Expression) -> None:
        """Record keys, and with them the cell-key noise, are hashed from the key's text. An
        output named like the key but computed (``upper(email)``, ``email || 'x'``, a rename)
        would give the same people new noise on every wording, and averaging those previews
        gives the exact count. So in every scope it is the key column itself."""
        for select in tree.find_all(exp.Select):
            for projection in select.expressions:
                if projection.alias_or_name != self.key_column:
                    continue
                inner = projection.this if isinstance(projection, exp.Alias) else projection
                while isinstance(inner, exp.Paren):
                    inner = inner.this
                if not (isinstance(inner, exp.Column) and inner.name == self.key_column):
                    self.fail(
                        "key_transform",
                        f"the key column {self.key_column!r} must be selected as it is",
                        f"Padhoc normalizes keys itself: select {self.key_column} without "
                        "functions, casts or a rename",
                    )

    def rewrite_time(self, tree: exp.Expression) -> exp.Expression:
        def transform(node: exp.Expression) -> exp.Expression:
            if isinstance(node, exp.CurrentTimestamp):
                return self.asof_literal()
            if isinstance(node, exp.CurrentDate):
                return self.asof_literal(as_date=True)
            if (
                isinstance(node, exp.Placeholder | exp.Parameter)
                and str(node.name).lower() == "asof"
            ):
                return self.asof_literal()
            return node

        return tree.transform(transform)

    def check_tables(self, tree: exp.Select) -> dict[str, Dataset]:
        """Validate and qualify every table reference. Returns alias → dataset for the outer scope."""
        aliases: dict[str, Dataset] = {}
        for table in list(tree.find_all(exp.Table)):
            if not isinstance(table.this, exp.Identifier):
                self.fail(
                    "table_function",
                    f"{table.sql(dialect=self.dialect)[:60]} is not a dataset",
                    "only catalog datasets can appear in FROM",
                )
                continue
            name = table.name
            if table.catalog:
                self.fail(
                    "unknown_dataset",
                    f"{table.sql(dialect=self.dialect)} uses a database qualifier",
                )
                continue
            if not table.db and _cte_in_scope(table):
                continue
            if table.db and table.db != self.views_schema:
                self.fail(
                    "unknown_dataset",
                    f"schema {table.db!r} is not available",
                    f"datasets live in {self.views_schema!r}",
                )
                continue
            dataset = self.catalog.dataset(name)
            if dataset is None:
                known = (
                    ", ".join(d.name for d in self.catalog.datasets_for_purpose(self.purpose))
                    or "none"
                )
                self.fail(
                    "unknown_dataset",
                    f"dataset {name!r} is not in the catalog",
                    f"datasets for purpose {self.purpose!r}: {known}",
                )
                continue
            if self.purpose not in dataset.purposes:
                self.fail(
                    "purpose_not_allowed",
                    f"dataset {name!r} is not released for purpose {self.purpose!r}",
                    f"allowed purposes: {', '.join(dataset.purposes) or 'none'}",
                )
            self.datasets_used.add(name)
            table.set("db", exp.Identifier(this=self.views_schema))
            # Only the outermost FROM/JOIN tables feed the alias map used for output checks.
            if table.find_ancestor(exp.Select) is tree:
                aliases[table.alias_or_name] = dataset
                aliases.setdefault(name, dataset)
        return aliases

    def check_scope_outputs(
        self,
        select: exp.Select,
        is_outer: bool,
        visible: dict[str, list[str]] | None = None,
    ) -> list[str]:
        """Check the output columns of one SELECT scope. Returns the output column names.
        ``visible`` holds the outputs of CTEs declared before this scope, which it may read."""
        tables: dict[str, Dataset] = {}
        derived: dict[str, list[str]] = dict(visible or {})
        with_ = select.args.get("with_")
        for cte in with_.expressions if isinstance(with_, exp.With) else []:
            inner = cte.this
            if isinstance(inner, exp.Select):
                derived[cte.alias_or_name] = self.check_scope_outputs(inner, False, derived)
        for table in select.find_all(exp.Table):
            if table.find_ancestor(exp.Select) is not select:
                continue
            if isinstance(table.this, exp.Identifier):
                dataset = self.catalog.dataset(table.name)
                if dataset is not None and table.name not in derived:
                    tables[table.alias_or_name] = dataset
                    tables.setdefault(table.name, dataset)
                elif table.name in derived:
                    derived.setdefault(table.alias_or_name, derived[table.name])
        for subquery in select.find_all(exp.Subquery):
            if subquery.find_ancestor(exp.Select) is select and isinstance(
                subquery.this, exp.Select
            ):
                derived[subquery.alias_or_name] = self.check_scope_outputs(
                    subquery.this, False, derived
                )

        def exportable(column: exp.Column) -> bool | None:
            """True/False for catalog columns, None when the column cannot be resolved."""
            qualifier = column.table
            if qualifier:
                if qualifier in derived:
                    return column.name in derived[qualifier] or None
                dataset = tables.get(qualifier)
                if dataset is None:
                    return None
                col = dataset.column(column.name)
                return None if col is None else col.exportable
            matches = [d.column(column.name) for d in tables.values()]
            found = [m for m in matches if m is not None]
            if found:
                return all(m.exportable for m in found)
            if any(column.name in cols for cols in derived.values()):
                return True
            return None

        outputs: list[str] = []
        single_dataset = (
            next(iter(tables.values())) if len({id(d) for d in tables.values()}) == 1 else None
        )
        new_expressions: list[exp.Expression] = []
        for expression in select.expressions:
            if isinstance(expression, exp.Star) or (
                isinstance(expression, exp.Column) and isinstance(expression.this, exp.Star)
            ):
                qualifier = expression.table if isinstance(expression, exp.Column) else ""
                dataset = tables.get(qualifier) if qualifier else single_dataset
                if dataset is None:
                    self.fail(
                        "star_not_allowed",
                        "SELECT * is only allowed from a single dataset",
                        "list the columns you need",
                    )
                    new_expressions.append(expression)
                    continue
                for col in dataset.exportable_columns:
                    new_expressions.append(exp.column(col.name, table=qualifier or None))
                    outputs.append(col.name)
                continue
            new_expressions.append(expression)
            name = expression.alias_or_name
            outputs.append(name)
            columns = (
                list(expression.find_all(exp.Column))
                if not isinstance(expression, exp.Column)
                else [expression]
            )
            # A column only a file of rows keeps inside (ADR 0016): it never leaves.
            stays_inside = is_outer and name in self.hidden_outputs
            for column in columns:
                status = exportable(column)
                if status is False and not self.aggregate and not stays_inside:
                    self.fail(
                        "column_not_exportable",
                        f"column {column.sql(dialect=self.dialect)} is not exportable",
                        "it can be used in WHERE but not in the output",
                    )
                elif status is None and not column.find_ancestor(exp.Subquery):
                    self.fail(
                        "unknown_column",
                        f"column {column.sql(dialect=self.dialect)} is not in the catalog",
                    )
        select.set("expressions", new_expressions)

        if is_outer and not self.aggregate and self.key_column not in outputs:
            self.fail(
                "key_column_missing",
                f"the key column {self.key_column!r} must be in the output",
                f"add {self.key_column} to the SELECT list",
            )
        if is_outer:
            duplicates = {name for name, n in Counter(outputs).items() if n > 1}
            if duplicates:
                self.fail(
                    "duplicate_output",
                    f"output columns must be unique: {sorted(duplicates)}",
                    "use aliases",
                )
            if select.args.get("limit") and not select.args.get("order"):
                self.warnings.append(
                    "LIMIT without ORDER BY: the selected rows are not deterministic"
                )
        return outputs


def validate_query(
    sql: str,
    *,
    catalog: Catalog,
    views_schema: str,
    purpose: str,
    key_column: str,
    asof: datetime,
    key_type: str | None = None,
    dialect: str = DIALECT,
    aggregate: bool = False,
    hidden_outputs: frozenset[str] = frozenset(),
) -> ValidatedQuery:
    """Validate and rewrite ``sql``. Raises ``QueryRejected`` listing every problem found.

    ``key_type`` decides whether the key column is sensitive: e-mail and phone keys always are
    (also when ``None``); an ``id`` key only when the catalog marks it as PII. ``aggregate`` is
    for SQL compiled from a structured question: its output is totals, not the key column.
    ``hidden_outputs`` are output columns of SQL Padhoc compiled for a file of rows that stay
    in the sealed snapshot and never leave (ADR 0016); they need not be exportable.
    """
    checker = _Checker(
        catalog,
        views_schema=views_schema,
        purpose=purpose,
        key_column=key_column,
        asof=asof,
        dialect=dialect,
        aggregate=aggregate,
        hidden_outputs=hidden_outputs,
    )
    if not sql or not sql.strip():
        raise QueryRejected(
            "query is empty", details={"problems": [{"code": "empty", "message": "query is empty"}]}
        )
    expanded = checker.expand_segments(sql.strip().rstrip(";"))
    parsed = checker.parse(expanded)
    if parsed is None or checker.problems:
        _raise(checker)
    assert parsed is not None
    agent_sql = parsed.copy()
    tree = checker.insert_segments(parsed)
    assert isinstance(tree, exp.Select)
    checker.check_forbidden(tree)
    checker.check_alias_lists(agent_sql)
    forbidden = {name.upper() for name in FORBIDDEN_FUNCTIONS}
    for name in disallowed_functions(agent_sql):
        if name not in forbidden:
            checker.fail(
                "function_not_allowed",
                f"{name.lower()}() is not on the list of allowed functions",
                "use common aggregate, text, number and date functions, or ask an admin for a "
                "segment",
            )
    rewritten = checker.rewrite_time(tree)
    assert isinstance(rewritten, exp.Select)
    tree = rewritten
    checker.check_tables(tree)
    outputs = checker.check_scope_outputs(tree, True)
    if checker.problems:
        _raise(checker)
    sensitive = check_sensitive(agent_sql, sensitive_names(catalog, key_column, key_type))
    for code, message, hint in sensitive.problems:
        checker.fail(code, message, hint)
    if not aggregate:
        checker.check_key_output(agent_sql)
    if checker.problems:
        _raise(checker)
    return ValidatedQuery(
        original=sql,
        resolved=tree.sql(dialect=dialect, pretty=False),
        datasets=sorted(checker.datasets_used),
        output_columns=outputs,
        asof=asof,
        segments_used=checker.segments_used,
        warnings=checker.warnings,
        sensitive_columns=[name for name in outputs if name in sensitive.names],
    )


def sensitive_names(catalog: Catalog, key_column: str, key_type: str | None) -> set[str]:
    names = {
        column.name for dataset in catalog.datasets for column in dataset.columns if column.pii
    }
    if key_type is None or key_type in SENSITIVE_KEY_TYPES:
        names.add(key_column)
    return names


def _raise(checker: _Checker) -> None:
    problems = [
        {"code": p.code, "message": p.message, **({"hint": p.hint} if p.hint else {})}
        for p in checker.problems
    ]
    summary = (
        problems[0]["message"]
        if len(problems) == 1
        else f"{len(problems)} problems: " + "; ".join(p["message"] for p in problems[:3])
    )
    raise QueryRejected(summary, details={"problems": problems})
