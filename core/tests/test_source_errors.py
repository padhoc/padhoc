"""A source's error reaches the agent only when it describes the query. Errors about a value
(a cast that failed on a first name) are named, not quoted, so no row reaches a tool result."""

from __future__ import annotations

import psycopg.errors as pg
import pytest

from padhoc_core.adapters import postgres, trino


@pytest.mark.parametrize(
    ("error", "shown"),
    [
        (pg.UndefinedColumn('column "nope" does not exist'), 'column "nope" does not exist'),
        (pg.SyntaxError('syntax error at or near "FORM"'), 'syntax error at or near "FORM"'),
        (pg.QueryCanceled("canceling statement due to statement timeout"), "statement timeout"),
    ],
)
def test_postgres_errors_about_the_query_are_quoted(error: Exception, shown: str) -> None:
    assert shown in postgres._query_failed("query", error).message  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "error",
    [
        pg.InvalidTextRepresentation('invalid input syntax for type integer: "Luuk"'),
        pg.InvalidDatetimeFormat('invalid input syntax for type date: "Luuk"'),
        pg.StringDataRightTruncation('value too long for type character varying(2): "Luuk"'),
    ],
)
def test_postgres_errors_about_a_value_are_named(error: Exception) -> None:
    failed = postgres._query_failed("query", error)  # type: ignore[arg-type]
    assert "Luuk" not in failed.message and failed.code == "query_failed"
    assert f"SQLSTATE {error.sqlstate}" in failed.message  # type: ignore[attr-defined]


class _TrinoError(Exception):
    def __init__(self, name: str, message: str) -> None:
        super().__init__(message)
        self.error_name, self.message = name, message


def test_trino_errors_about_a_value_are_named() -> None:
    cast = trino._query_failed("query", _TrinoError("INVALID_CAST_ARGUMENT", "Cannot cast 'Luuk'"))
    assert "Luuk" not in cast.message and "invalid_cast_argument" in cast.message
    column = trino._query_failed("query", _TrinoError("COLUMN_NOT_FOUND", "Column 'x' not found"))
    assert "Column 'x' not found" in column.message
