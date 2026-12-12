"""Sensitive columns: values may leave in the file, but an agent may not test them.

A report shows counts. If an agent could compare an e-mail address with a value it chose
(``WHERE email = '…'``, ``LIKE 'a%'``, ``CASE WHEN email = …``), every count would answer a
question about one person: is she in the database, does she have consent, is her internal
score above 0.7. So the key column (for e-mail and phone keys) and every PII column are
*sensitive*, and the agent's own SQL may use them only in ways that compare data with data:

- in the output, where they are masked in reports;
- in ``GROUP BY``, ``ORDER BY`` and ``COUNT(…)``;
- in ``IS [NOT] NULL``;
- in ``=`` between two sensitive columns (a join), or ``IN (SELECT <sensitive column> …)``.

A column computed from a sensitive column (``lower(email) AS e``, ``left(email, 3) AS p``) is
sensitive too, and a column named like a sensitive one must come from one, so a literal cannot
be smuggled in through a CTE (``WITH x AS (SELECT 'someone@…' AS email) …``). It must also be
that column as it is, apart from ``lower``, ``upper``, ``trim`` and casts: reports show the first
character of a PII column and of an e-mail key, so ``substring(email, 2) AS email`` would show
the second, and the next preview the third. Under a name of its own a computed column shows
nothing in reports (``report.column_policies``). The checks run on the agent's query before
``{{segment:…}}`` macros are expanded: segments are written by admins and published in the
catalog, so they may filter on whatever the admin decides.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlglot import exp

# Wrappers that keep a column a plain reference: comparing lower(a.email) = lower(b.email) is
# still data against data.
_PURE_WRAPPERS = (exp.Paren, exp.Lower, exp.Upper, exp.Trim, exp.Cast)
# Clauses where a sensitive column may only appear inside an allowed comparison.
_FILTER_CLAUSES = frozenset({"where", "having", "qualify", "joins", "prewhere"})


def _pass_through(expression: exp.Expression) -> exp.Column | None:
    """The column a value is, when it is one apart from case, surrounding spaces and type: the
    first character a mask shows is then the column's own."""
    node: exp.Expression | None = expression
    while isinstance(node, exp.Paren | exp.Lower | exp.Upper | exp.Cast | exp.Trim):
        if isinstance(node, exp.Trim) and node.args.get("expression") is not None:
            return None  # trim(leading 'f' from email) moves the next character to the front
        node = node.this
    return node if isinstance(node, exp.Column) else None


@dataclass(slots=True)
class SensitiveCheck:
    """Outcome: problems as ``(code, message, hint)`` and the final set of sensitive names."""

    names: set[str]
    problems: list[tuple[str, str, str | None]] = field(default_factory=list)


def _projection_parts(projection: exp.Expression) -> tuple[str, exp.Expression]:
    inner = projection.this if isinstance(projection, exp.Alias) else projection
    return projection.alias_or_name, inner


def _referenced(expression: exp.Expression) -> set[str]:
    """Column names a value is computed from; a count of values does not carry them."""
    if isinstance(expression, exp.Column):
        return {expression.name}
    return {
        column.name
        for column in expression.find_all(exp.Column)
        if not any(isinstance(node, exp.Count) for node in _ancestors(column, expression))
    }


def _ancestors(node: exp.Expr, top: exp.Expr) -> list[exp.Expr]:
    chain: list[exp.Expr] = []
    current = node.parent
    while current is not None:
        chain.append(current)
        if current is top:
            break
        current = current.parent
    return chain


def _pure_column(expression: exp.Expression | None) -> exp.Column | None:
    node = expression
    while isinstance(node, _PURE_WRAPPERS):
        node = node.this
    return node if isinstance(node, exp.Column) else None


def _emptiness(node: exp.Expr) -> exp.Column | None:
    """``NULLIF(<column>, '')``: whether a value is empty, which says no more than IS NULL. Padhoc
    writes it to count only people whose key is filled in."""
    if not isinstance(node, exp.Nullif):
        return None
    empty = node.expression
    if not (isinstance(empty, exp.Literal) and empty.is_string and empty.this == ""):
        return None
    return _pure_column(node.this)


def _has_literal(expression: exp.Expression) -> bool:
    return any(
        isinstance(node, exp.Literal | exp.Placeholder | exp.Parameter)
        for node in expression.walk()
    )


def _is_predicate(node: exp.Expr) -> bool:
    """Nodes that compare values. ``NULLIF(a, b)`` is ``CASE WHEN a = b …``, and
    ``GREATEST``/``LEAST`` pick by comparing, so they count too."""
    return isinstance(
        node,
        exp.Predicate
        | exp.Case
        | exp.If
        | exp.Any
        | exp.All
        | exp.Nullif
        | exp.Greatest
        | exp.Least,
    )


class _Checker:
    def __init__(self, tree: exp.Select, names: set[str]) -> None:
        self.tree = tree
        self.names = set(names)
        # The columns of the data; reports mask these with their first character.
        self.columns = set(names)
        # Names that hold a sensitive value changed beyond case, spaces and type, in any scope.
        self.transformed: set[str] = set()
        self.problems: list[tuple[str, str, str | None]] = []

    def fail(self, code: str, message: str, hint: str | None = None) -> None:
        problem = (code, message, hint)
        if problem not in self.problems:
            self.problems.append(problem)

    def propagate(self) -> None:
        """An output computed from a sensitive column is sensitive, in every scope."""
        selects = list(self.tree.find_all(exp.Select))
        changed = True
        while changed:
            changed = False
            for select in selects:
                for projection in select.expressions:
                    name, inner = _projection_parts(projection)
                    if name and name not in self.names and _referenced(inner) & self.names:
                        self.names.add(name)
                        changed = True

    def trace_transforms(self) -> None:
        """Names are tracked across scopes, so a name changed anywhere counts as changed."""
        selects = list(self.tree.find_all(exp.Select))
        changed = True
        while changed:
            changed = False
            for select in selects:
                for projection in select.expressions:
                    name, inner = _projection_parts(projection)
                    if not name or name in self.transformed:
                        continue
                    if not (_referenced(inner) & self.names):
                        continue
                    column = _pass_through(inner)
                    if column is None or column.name in self.transformed:
                        self.transformed.add(name)
                        changed = True

    def check_origins(self) -> None:
        """A column named like a sensitive one must be computed from one; named like a column
        of the data, it must be a column of the data as it is."""
        for select in self.tree.find_all(exp.Select):
            for projection in select.expressions:
                name, inner = _projection_parts(projection)
                if name in self.names and not (_referenced(inner) & self.names):
                    self.fail(
                        "sensitive_origin",
                        f"column {name!r} must come from the data",
                        f"select {name} from a dataset instead of computing it",
                    )
                elif name in self.columns and name in self.transformed:
                    self.fail(
                        "sensitive_transform",
                        f"column {name!r} must be selected as it is",
                        "lower(), upper(), trim() and casts are fine; give a column computed "
                        "from it a name of its own (reports then hide its values)",
                    )

    def check_uses(self) -> None:
        for column in self.tree.find_all(exp.Column):
            if column.name in self.names:
                self._check_use(column)

    def _check_use(self, column: exp.Column) -> None:
        path: list[exp.Expr] = []
        node: exp.Expr = column
        while node.parent is not None and not isinstance(node.parent, exp.Select):
            node = node.parent
            path.append(node)
        clause = node.arg_key if isinstance(node.parent, exp.Select) else ""
        label = column.sql()
        for step in path:
            if isinstance(step, exp.Count):
                return  # counting values reveals none of them
            if _is_predicate(step):
                if not self._allowed_comparison(step):
                    self.fail(
                        "sensitive_filter",
                        f"{label} is sensitive and cannot be compared with a value",
                        "filter on a non-PII column, or ask an admin for a segment or a column "
                        "such as email_domain; IS NULL and joins between datasets are allowed",
                    )
                return
        if clause in _FILTER_CLAUSES:
            self.fail(
                "sensitive_filter",
                f"{label} is sensitive and cannot be used to filter rows",
                "IS NULL, IS NOT NULL and joins between datasets are allowed",
            )

    def _allowed_comparison(self, predicate: exp.Expr) -> bool:
        if isinstance(predicate, exp.Nullif):
            return _emptiness(predicate) is not None
        if isinstance(predicate, exp.Is):
            # Only the column's own nullness: NULLIF(email, '…') IS NULL tests the value.
            return (
                isinstance(predicate.expression, exp.Null)
                and _pure_column(predicate.this) is not None
            )
        if isinstance(predicate, exp.EQ | exp.NullSafeEQ):
            left = _pure_column(predicate.this)
            right = _pure_column(predicate.expression)
            return (
                left is not None
                and right is not None
                and left.name in self.names
                and right.name in self.names
                and not _has_literal(predicate)
            )
        if isinstance(predicate, exp.In):
            query = predicate.args.get("query")
            target = _pure_column(predicate.this)
            if query is None or predicate.expressions or target is None:
                return False
            select = query.this if isinstance(query, exp.Subquery) else query
            if not isinstance(select, exp.Select) or len(select.expressions) != 1:
                return False
            _, inner = _projection_parts(select.expressions[0])
            source = _pure_column(inner)
            return source is not None and source.name in self.names and not _has_literal(inner)
        return False


def check_sensitive(tree: exp.Select, sensitive: set[str]) -> SensitiveCheck:
    """Check how the agent's query uses ``sensitive`` columns. ``tree`` is not modified."""
    checker = _Checker(tree, sensitive)
    checker.propagate()
    checker.trace_transforms()
    checker.check_origins()
    checker.check_uses()
    return SensitiveCheck(names=checker.names, problems=checker.problems)
