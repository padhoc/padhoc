"""Trino adapter, for lakehouses (ADR 0012): Iceberg, Delta or Hive tables behind Trino.

The policy lives where it lives for PostgreSQL: in views the platform team publishes in one
schema, readable by a user that may only ``SELECT`` there (Trino access control, Unity Catalog,
Lake Formation or Ranger). Trino has no read-only session switch, so ``test`` asks Trino whether
the user could create a table, without creating one (``EXPLAIN (TYPE VALIDATE)``).

An export is one statement. Trino plans it against one snapshot of every Iceberg or Delta table
it reads, so the file is still one moment in time; ``executed_at`` is when the statement began.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from padhoc_core.adapters import targets
from padhoc_core.adapters.base import ColumnInfo, StreamHeader
from padhoc_core.arrow import trino_arrow_type_name
from padhoc_core.catalog.introspect import draft_from_rows
from padhoc_core.catalog.schema import Catalog
from padhoc_core.errors import SourceUnavailable


class TrinoConnection(BaseModel):
    """Connection settings as stored (encrypted) for a Trino source."""

    type: Literal["trino"] = "trino"
    host: str
    port: int = 443
    user: str
    password: str = ""
    catalog: str = Field(description="Trino catalog that holds the views schema, e.g. 'lakehouse'")
    http_scheme: Literal["http", "https"] = "https"
    verify_tls: bool = True

    def public_meta(self) -> dict[str, Any]:
        return {
            "type": "trino",
            "host": self.host,
            "port": self.port,
            "user": self.user,
            "catalog": self.catalog,
            "http_scheme": self.http_scheme,
            "verify_tls": self.verify_tls,
        }


@dataclass(slots=True)
class TrinoAdapter:
    connection: TrinoConnection
    statement_timeout_ms: int = 120_000
    type: str = field(default="trino", init=False)
    query_language: str = field(default="sql", init=False)
    adapter_version: str = field(default="1", init=False)

    def _connect(self, source: str = "padhoc") -> Any:
        import trino

        auth = (
            trino.auth.BasicAuthentication(self.connection.user, self.connection.password)
            if self.connection.password
            else None
        )
        seconds = max(1, self.statement_timeout_ms // 1000)
        targets.check_host(self.connection.host, self.connection.port)
        try:
            return trino.dbapi.connect(  # type: ignore[no-untyped-call]
                host=self.connection.host,
                port=self.connection.port,
                user=self.connection.user,
                catalog=self.connection.catalog,
                http_scheme=self.connection.http_scheme,
                auth=auth,
                verify=self.connection.verify_tls,
                source=source,
                request_timeout=seconds + 30,
                session_properties={"query_max_execution_time": f"{seconds}s"},
            )
        except Exception as exc:
            raise SourceUnavailable(f"could not connect to source: {_clean(exc)}") from exc

    def _execute(self, cursor: Any, sql: str, what: str) -> None:
        try:
            cursor.execute(sql)
        except Exception as exc:
            if _is_connection_error(exc):
                raise SourceUnavailable(f"could not reach Trino: {_clean(exc)}") from exc
            raise _query_failed(what, exc) from exc

    @staticmethod
    def _fetch(what: str, fetch: Any, *args: Any) -> Any:
        """Trino returns from ``execute`` once the first rows arrive: a value that fails a cast
        further on fails while rows are read."""
        try:
            return fetch(*args)
        except Exception as exc:
            if _is_connection_error(exc):
                raise SourceUnavailable(f"could not reach Trino: {_clean(exc)}") from exc
            raise _query_failed(what, exc) from exc

    @staticmethod
    def _columns(cursor: Any) -> list[ColumnInfo]:
        return [
            ColumnInfo(
                name=column[0],
                db_type=str(column[1]),
                arrow_type=trino_arrow_type_name(str(column[1])),
            )
            for column in cursor.description or []
        ]

    # -- operations --------------------------------------------------------------------------

    def test(self, views_schema: str = "padhoc") -> dict[str, Any]:
        connection = self._connect("padhoc-test")
        try:
            cursor = connection.cursor()
            self._execute(cursor, "SELECT version(), current_user", "connection test")
            row = cursor.fetchone()
            self._execute(
                cursor,
                "SELECT count(*) FROM information_schema.schemata "
                f"WHERE schema_name = {_literal(views_schema)}",
                "schema lookup",
            )
            has_schema = (cursor.fetchone() or [0])[0] > 0
            writable = True
            try:
                cursor.execute(
                    f"EXPLAIN (TYPE VALIDATE) CREATE TABLE {_ident(views_schema)}.padhoc_probe AS "
                    "SELECT 1 AS id"
                )
                cursor.fetchall()
            except Exception:
                writable = False
        finally:
            connection.close()
        return {
            "ok": True,
            "server_version": f"Trino {row[0]}" if row else "Trino",
            "user": row[1] if row else self.connection.user,
            "transaction_read_only": not writable,
            "has_padhoc_schema": bool(has_schema),
            "can_write_temp": writable,
        }

    def introspect(self, schema: str) -> Catalog:
        connection = self._connect("padhoc-introspect")
        try:
            cursor = connection.cursor()
            self._execute(
                cursor,
                "SELECT table_name FROM information_schema.tables "
                f"WHERE table_schema = {_literal(schema)} ORDER BY table_name",
                "introspection",
            )
            names = [str(row[0]) for row in cursor.fetchall()]
            self._execute(
                cursor,
                "SELECT table_name, comment FROM system.metadata.table_comments "
                f"WHERE catalog_name = {_literal(self.connection.catalog)} "
                f"AND schema_name = {_literal(schema)}",
                "introspection",
            )
            comments = {str(row[0]): row[1] for row in cursor.fetchall()}
            views = [{"name": name, "comment": comments.get(name)} for name in names]
            columns_by_view: dict[str, list[dict[str, Any]]] = {}
            for name in names:
                self._execute(
                    cursor, f"SHOW COLUMNS FROM {_ident(schema)}.{_ident(name)}", "introspection"
                )
                columns_by_view[name] = [
                    {"name": row[0], "data_type": row[1], "nullable": True, "comment": row[3]}
                    for row in cursor.fetchall()
                ]
        finally:
            connection.close()
        return draft_from_rows(views, columns_by_view)

    def count(self, sql: str) -> int:
        connection = self._connect("padhoc-count")
        try:
            cursor = connection.cursor()
            self._execute(cursor, f"SELECT count(*) FROM ({sql}) AS padhoc_q", "count")
            row = self._fetch("count", cursor.fetchone)
        finally:
            connection.close()
        return int(row[0]) if row else 0

    def sample(self, sql: str, limit: int) -> tuple[list[ColumnInfo], list[tuple[Any, ...]]]:
        connection = self._connect("padhoc-preview")
        try:
            cursor = connection.cursor()
            self._execute(cursor, f"SELECT * FROM ({sql}) AS padhoc_q LIMIT {int(limit)}", "query")
            rows = [tuple(row) for row in self._fetch("query", cursor.fetchall)]
            columns = self._columns(cursor)
        finally:
            connection.close()
        return columns, rows

    def stream(self, sql: str, chunk_rows: int) -> Iterator[StreamHeader | list[tuple[Any, ...]]]:
        """Yield a ``StreamHeader`` first, then lists of rows, from one statement."""
        connection = self._connect("padhoc-export")
        try:
            cursor = connection.cursor()
            executed_at = datetime.now(UTC)
            self._execute(cursor, sql, "export query")
            first = [
                tuple(row) for row in self._fetch("export query", cursor.fetchmany, chunk_rows)
            ]
            yield StreamHeader(executed_at=executed_at, columns=self._columns(cursor))
            if first:
                yield first
            while True:
                chunk = self._fetch("export query", cursor.fetchmany, chunk_rows)
                if not chunk:
                    break
                yield [tuple(row) for row in chunk]
        finally:
            connection.close()


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _ident(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _is_connection_error(exc: Exception) -> bool:
    name = type(exc).__name__
    return name in ("ConnectionError", "ConnectTimeout", "ReadTimeout", "HttpError") or isinstance(
        exc, OSError
    )


def _clean(exc: Exception) -> str:
    message = getattr(exc, "message", None) or str(exc)
    lines = str(message).strip().splitlines()
    return lines[0][:300] if lines else exc.__class__.__name__


# Errors Trino raises while it analyses a query: their messages quote the query, not data.
# Others (``Cannot cast '<a first name>' to INT``) are named, not quoted.
_QUOTABLE_ERRORS = frozenset(
    {
        "SYNTAX_ERROR",
        "COLUMN_NOT_FOUND",
        "TABLE_NOT_FOUND",
        "SCHEMA_NOT_FOUND",
        "CATALOG_NOT_FOUND",
        "FUNCTION_NOT_FOUND",
        "AMBIGUOUS_NAME",
        "MISSING_COLUMN_NAME",
        "EXPRESSION_NOT_AGGREGATE",
        "PERMISSION_DENIED",
        "EXCEEDED_TIME_LIMIT",
    }
)


def _query_failed(what: str, exc: Exception) -> SourceUnavailable:
    name = getattr(exc, "error_name", None)
    if name in _QUOTABLE_ERRORS:
        detail = _clean(exc)
    else:
        detail = f"the source could not run it ({str(name or type(exc).__name__).lower()})"
    return SourceUnavailable(f"{what} failed: {detail}", code="query_failed", status=422)
