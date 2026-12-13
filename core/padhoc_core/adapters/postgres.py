"""PostgreSQL adapter: read-only, statement timeout, server-side cursor, one REPEATABLE READ
transaction per export so the whole snapshot is a single moment in time."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg import sql as pgsql
from pydantic import BaseModel, Field

from padhoc_core.adapters import targets
from padhoc_core.adapters.base import ColumnInfo, StreamHeader
from padhoc_core.arrow import arrow_type_name
from padhoc_core.catalog.introspect import introspect as _introspect
from padhoc_core.catalog.schema import Catalog
from padhoc_core.errors import SourceUnavailable


class PostgresConnection(BaseModel):
    """Connection settings as stored (encrypted) for a source."""

    host: str
    port: int = 5432
    dbname: str
    user: str
    password: str = ""
    sslmode: str = Field(
        default="prefer", pattern="^(disable|allow|prefer|require|verify-ca|verify-full)$"
    )
    options: dict[str, str] = Field(default_factory=dict)

    def conninfo(
        self,
        *,
        statement_timeout_ms: int,
        application_name: str = "padhoc",
        hostaddr: list[str] | None = None,
    ) -> str:
        """``hostaddr`` are the addresses ``targets.check_postgres`` checked: libpq connects to
        those, in turn, and still names ``host`` for TLS."""
        options = (
            f"-c statement_timeout={int(statement_timeout_ms)} -c default_transaction_read_only=on"
        )
        count = len(hostaddr) if hostaddr else 1
        pinned = {"hostaddr": ",".join(hostaddr)} if hostaddr else {}
        return psycopg.conninfo.make_conninfo(
            **pinned,
            host=",".join([self.host] * count),
            port=",".join([str(self.port)] * count),
            dbname=self.dbname,
            user=self.user,
            password=self.password,
            sslmode=self.sslmode,
            application_name=application_name,
            options=options,
            connect_timeout=10,
            **self.options,
        )

    def public_meta(self) -> dict[str, Any]:
        return {
            "host": self.host,
            "port": self.port,
            "dbname": self.dbname,
            "user": self.user,
            "sslmode": self.sslmode,
            "options": dict(self.options),
        }


@dataclass(slots=True)
class PostgresAdapter:
    connection: PostgresConnection
    statement_timeout_ms: int = 120_000
    type: str = field(default="postgres", init=False)
    query_language: str = field(default="sql", init=False)
    adapter_version: str = field(default="1", init=False)

    def _connect(self, application_name: str = "padhoc") -> psycopg.Connection[Any]:
        connection = self.connection
        hostaddr = targets.check_postgres(
            connection.host,
            connection.port,
            connection.dbname,
            connection.options,
            _metadata_url(),
            user=connection.user,
        )
        try:
            return psycopg.connect(
                connection.conninfo(
                    statement_timeout_ms=self.statement_timeout_ms,
                    application_name=application_name,
                    hostaddr=hostaddr,
                ),
                autocommit=False,
            )
        except psycopg.OperationalError as exc:
            raise SourceUnavailable(f"could not connect to source: {exc}".strip()) from exc

    @staticmethod
    def _columns(
        cursor: psycopg.Cursor[Any], connection: psycopg.Connection[Any]
    ) -> list[ColumnInfo]:
        infos: list[ColumnInfo] = []
        for column in cursor.description or []:
            type_info = connection.adapters.types.get(column.type_code)
            db_type = type_info.name if type_info is not None else "unknown"
            infos.append(
                ColumnInfo(name=column.name, db_type=db_type, arrow_type=arrow_type_name(db_type))
            )
        return infos

    # -- operations --------------------------------------------------------------------------

    def test(self) -> dict[str, Any]:
        with self._connect("padhoc-test") as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT version(), current_user, current_setting('transaction_read_only')"
            )
            row = cursor.fetchone()
            assert row is not None
            cursor.execute("SELECT count(*) FROM pg_namespace WHERE nspname = %s", ("padhoc",))
            has_schema = (cursor.fetchone() or [0])[0] > 0
            writable = False
            try:
                cursor.execute("CREATE TEMP TABLE padhoc_probe (id int)")
                writable = True
            except psycopg.Error:
                writable = False
            connection.rollback()
        return {
            "ok": True,
            "server_version": str(row[0]).split(" on ")[0],
            "user": row[1],
            "transaction_read_only": row[2] == "on",
            "has_padhoc_schema": bool(has_schema),
            "can_write_temp": writable,
        }

    def introspect(self, schema: str) -> Catalog:
        with self._connect("padhoc-introspect") as connection:
            try:
                return _introspect(connection, schema)
            finally:
                connection.rollback()

    def count(self, sql: str) -> int:
        query = pgsql.SQL("SELECT count(*) FROM ({}) AS padhoc_q").format(pgsql.SQL(sql))
        with self._connect("padhoc-count") as connection, connection.cursor() as cursor:
            try:
                cursor.execute(query)
                row = cursor.fetchone()
            except psycopg.Error as exc:
                raise _query_failed("count", exc) from exc
            finally:
                connection.rollback()
        return int(row[0]) if row else 0

    def sample(self, sql: str, limit: int) -> tuple[list[ColumnInfo], list[tuple[Any, ...]]]:
        query = pgsql.SQL("SELECT * FROM ({}) AS padhoc_q LIMIT {}").format(
            pgsql.SQL(sql), pgsql.Literal(int(limit))
        )
        with self._connect("padhoc-preview") as connection, connection.cursor() as cursor:
            try:
                cursor.execute(query)
                rows = cursor.fetchall()
                columns = self._columns(cursor, connection)
            except psycopg.Error as exc:
                raise _query_failed("query", exc) from exc
            finally:
                connection.rollback()
        return columns, rows

    def stream(self, sql: str, chunk_rows: int) -> Iterator[StreamHeader | list[tuple[Any, ...]]]:
        """Yield a ``StreamHeader`` first, then lists of rows, inside one REPEATABLE READ transaction."""
        connection = self._connect("padhoc-export")
        try:
            with connection.cursor() as setup:
                setup.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
                setup.execute("SELECT now()")
                started = setup.fetchone()
            executed_at = started[0] if started else datetime.now(UTC)
            if executed_at.tzinfo is None:
                executed_at = executed_at.replace(tzinfo=UTC)
            with connection.cursor(name="padhoc_export", withhold=False) as cursor:
                cursor.itersize = chunk_rows

                def fetch() -> list[tuple[Any, ...]]:
                    # A value that fails a cast fails here, while rows are read.
                    try:
                        return cursor.fetchmany(chunk_rows)
                    except psycopg.Error as exc:
                        raise _query_failed("export query", exc) from exc

                try:
                    cursor.execute(pgsql.SQL(sql))
                except psycopg.Error as exc:
                    raise _query_failed("export query", exc) from exc
                # Named cursors expose description only after the first fetch in some drivers;
                # fetch the first chunk before yielding the header.
                first = fetch()
                yield StreamHeader(
                    executed_at=executed_at, columns=self._columns(cursor, connection)
                )
                if first:
                    yield first
                while True:
                    chunk = fetch()
                    if not chunk:
                        break
                    yield chunk
        finally:
            try:
                connection.rollback()
            finally:
                connection.close()


def _metadata_url() -> str | None:
    """Padhoc's own database, which no source may be. Without settings (a test of the adapter
    alone) there is none to compare with."""
    from padhoc_core.config import get_settings

    try:
        return get_settings().psycopg_url
    except ValueError:
        return None


def _clean(exc: Exception) -> str:
    message = str(exc).strip().splitlines()
    return message[0] if message else exc.__class__.__name__


# SQLSTATE classes whose messages describe the query and never quote a value from the data:
# 42 (syntax, unknown names, types, privileges) and 57014 (statement timeout). Other messages,
# data exceptions above all (``invalid input syntax for type integer: "<a first name>"``),
# would put a row's value in front of the agent: those errors are named, not quoted.
_QUOTABLE_SQLSTATES = ("42", "57014")


def _query_failed(what: str, exc: psycopg.Error) -> SourceUnavailable:
    state = exc.sqlstate or ""
    if state.startswith(_QUOTABLE_SQLSTATES):
        detail = _clean(exc)
    else:
        name = re.sub(r"(?<!^)(?=[A-Z])", "_", type(exc).__name__).lower()
        detail = f"the source could not run it ({name}{f', SQLSTATE {state}' if state else ''})"
    return SourceUnavailable(f"{what} failed: {detail}", code="query_failed", status=422)
