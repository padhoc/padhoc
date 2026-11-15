"""Functions an agent's SQL may call (ADR 0013): an allow-list, where there used to be only a
deny-list. What is not here is rejected, so a function a database adds tomorrow is not
reachable until someone decides it should be. Admin-written segments are not checked: they are
reviewed and published in the catalog.

Names are sqlglot's (``sql_name()`` for functions it knows, the written name otherwise),
upper-cased. The compiler for structured definitions only emits functions from this list.
"""

from __future__ import annotations

from sqlglot import exp

# fmt: off
ALLOWED_FUNCTIONS = frozenset(
    {
        # aggregates
        "COUNT", "COUNT_IF", "SUM", "AVG", "MIN", "MAX", "BOOL_AND", "BOOL_OR", "LOGICAL_AND",
        "LOGICAL_OR", "ARRAY_AGG", "GROUP_CONCAT", "STRING_AGG", "STDDEV", "STDDEV_POP",
        "STDDEV_SAMP", "VARIANCE", "VARIANCE_POP", "VAR_SAMP", "VAR_POP", "MEDIAN",
        "PERCENTILE_CONT", "PERCENTILE_DISC", "APPROX_DISTINCT", "APPROX_COUNT_DISTINCT",
        "ANY_VALUE", "CORR", "COVAR_POP", "COVAR_SAMP",
        # windows
        "ROW_NUMBER", "RANK", "DENSE_RANK", "PERCENT_RANK", "CUME_DIST", "NTILE", "LAG",
        "LEAD", "FIRST_VALUE", "LAST_VALUE", "NTH_VALUE",
        # logic and casts
        "CASE", "IF", "COALESCE", "NULLIF", "IFNULL", "NVL", "GREATEST", "LEAST", "CAST",
        "TRY_CAST", "EXISTS",
        # numbers
        "ABS", "ROUND", "FLOOR", "CEIL", "CEILING", "MOD", "POW", "POWER", "SQRT", "LN", "LOG",
        "LOG10", "LOG2", "EXP", "SIGN", "TRUNC", "DIV", "WIDTH_BUCKET", "SAFE_DIVIDE",
        # text
        "LOWER", "UPPER", "TRIM", "LTRIM", "RTRIM", "BTRIM", "LENGTH", "CHAR_LENGTH",
        "CHARACTER_LENGTH", "SUBSTRING", "SUBSTR", "LEFT", "RIGHT", "CONCAT", "CONCAT_WS",
        "REPLACE", "SPLIT_PART", "STR_POSITION", "STRPOS", "POSITION", "LPAD", "RPAD",
        "INITCAP", "REVERSE", "STARTS_WITH", "REGEXP_LIKE", "REGEXP_REPLACE", "REGEXP_EXTRACT",
        "REGEXP_SUBSTR", "MD5", "MD5_DIGEST", "TO_HEX", "HEX", "LOWER_HEX", "TO_UTF8", "ENCODE",
        "FROM_BASE", "UNICODE", "ASCII",
        # dates and times (now() and friends are rewritten to :asof before this check)
        "CURRENT_DATE", "CURRENT_TIMESTAMP", "DATE_TRUNC", "TIMESTAMP_TRUNC", "DATETIME_TRUNC",
        "EXTRACT", "DATE_PART", "DATE", "DATE_ADD", "DATE_SUB", "DATE_DIFF", "DATEDIFF",
        "TIMESTAMP_DIFF", "TIMESTAMP_ADD", "TIMESTAMP_SUB", "AGE", "TO_CHAR", "TIME_TO_STR",
        "STR_TO_TIME", "STR_TO_DATE", "TO_DATE", "TO_TIMESTAMP", "MAKE_DATE", "DATE_FROM_PARTS",
        "TS_OR_DS_TO_DATE", "TS_OR_DS_ADD", "TS_OR_DS_DIFF", "YEAR", "QUARTER", "MONTH", "WEEK",
        "DAY", "DAY_OF_WEEK", "DAY_OF_MONTH", "DAY_OF_YEAR", "HOUR", "MINUTE", "SECOND",
        "LAST_DAY", "JUSTIFY_DAYS", "JUSTIFY_INTERVAL", "TIMESTAMP_FROM_PARTS", "AT_TIME_ZONE",
        "CONVERT_TIMEZONE", "TIME_STR_TO_TIME", "TIME_STR_TO_DATE", "TS_OR_DS_TO_TIMESTAMP",
        "UNIX_TO_TIME", "TIME_TO_UNIX", "FROM_UNIXTIME", "TO_UNIXTIME",
        # arrays and JSON values in a column
        "ARRAY", "ARRAY_LENGTH", "ARRAY_SIZE", "CARDINALITY", "ARRAY_CONTAINS", "ARRAY_TO_STRING",
        "ARRAY_JOIN", "CONTAINS", "JSON_EXTRACT", "JSON_EXTRACT_SCALAR", "JSONB_EXTRACT",
        "JSONB_EXTRACT_SCALAR", "JSON_EXTRACT_PATH_TEXT", "JSON_FORMAT", "JSON_PARSE",
    }
)
# fmt: on


def function_name(node: exp.Func) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name).upper()
    return node.sql_name().upper()


def disallowed_functions(tree: exp.Expr) -> list[str]:
    """Names of functions in ``tree`` that are not on the allow-list, in order of appearance."""
    found: list[str] = []
    for node in tree.walk():
        # AND, OR and COLLATE are operators that sqlglot models as functions; a function in FROM
        # is rejected as a table function by the validator.
        if (
            isinstance(node, exp.Func)
            and not isinstance(node, exp.Connector | exp.Collate)
            and not isinstance(node.parent, exp.Table)
        ):
            name = function_name(node)
            if name not in ALLOWED_FUNCTIONS and name not in found:
                found.append(name)
    return found
