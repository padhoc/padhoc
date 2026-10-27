"""PostgreSQL adapter: read-only, statement timeout, server-side cursor, one REPEATABLE READ
transaction per export so the whole snapshot is a single moment in time."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg import sql as pgsql
from pydantic import BaseModel, Field

from sealpod_core.adapters.base import ColumnInfo, StreamHeader
from sealpod_core.arrow import arrow_type_name
from sealpod_core.catalog.introspect import introspect as _introspect
from sealpod_core.catalog.schema import Catalog
from sealpod_core.errors import SourceUnavailable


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

    def conninfo(self, *, statement_timeout_ms: int, application_name: str = "sealpod") -> str:
        options = (
            f"-c statement_timeout={int(statement_timeout_ms)} -c default_transaction_read_only=on"
        )
        return psycopg.conninfo.make_conninfo(
            host=self.host,
            port=self.port,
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
        }


@dataclass(slots=True)
class PostgresAdapter:
    connection: PostgresConnection
    statement_timeout_ms: int = 120_000
    type: str = field(default="postgres", init=False)
    query_language: str = field(default="sql", init=False)
    adapter_version: str = field(default="1", init=False)

    def _connect(self, application_name: str = "sealpod") -> psycopg.Connection[Any]:
        try:
            return psycopg.connect(
                self.connection.conninfo(
                    statement_timeout_ms=self.statement_timeout_ms,
                    application_name=application_name,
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
        with self._connect("sealpod-test") as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT version(), current_user, current_setting('transaction_read_only')"
            )
            row = cursor.fetchone()
            assert row is not None
            cursor.execute("SELECT count(*) FROM pg_namespace WHERE nspname = %s", ("sealpod",))
            has_schema = (cursor.fetchone() or [0])[0] > 0
            writable = False
            try:
                cursor.execute("CREATE TEMP TABLE sealpod_probe (id int)")
                writable = True
            except psycopg.Error:
                writable = False
            connection.rollback()
        return {
            "ok": True,
            "server_version": str(row[0]).split(" on ")[0],
            "user": row[1],
            "transaction_read_only": row[2] == "on",
            "has_sealpod_schema": bool(has_schema),
            "can_write_temp": writable,
        }

    def introspect(self, schema: str) -> Catalog:
        with self._connect("sealpod-introspect") as connection:
            try:
                return _introspect(connection, schema)
            finally:
                connection.rollback()

    def count(self, sql: str) -> int:
        query = pgsql.SQL("SELECT count(*) FROM ({}) AS sealpod_q").format(pgsql.SQL(sql))
        with self._connect("sealpod-count") as connection, connection.cursor() as cursor:
            try:
                cursor.execute(query)
                row = cursor.fetchone()
            except psycopg.Error as exc:
                raise SourceUnavailable(
                    f"count failed: {_clean(exc)}", code="query_failed", status=422
                ) from exc
            finally:
                connection.rollback()
        return int(row[0]) if row else 0

    def sample(self, sql: str, limit: int) -> tuple[list[ColumnInfo], list[tuple[Any, ...]]]:
        query = pgsql.SQL("SELECT * FROM ({}) AS sealpod_q LIMIT {}").format(
            pgsql.SQL(sql), pgsql.Literal(int(limit))
        )
        with self._connect("sealpod-preview") as connection, connection.cursor() as cursor:
            try:
                cursor.execute(query)
                rows = cursor.fetchall()
                columns = self._columns(cursor, connection)
            except psycopg.Error as exc:
                raise SourceUnavailable(
                    f"query failed: {_clean(exc)}", code="query_failed", status=422
                ) from exc
            finally:
                connection.rollback()
        return columns, rows

    def stream(self, sql: str, chunk_rows: int) -> Iterator[StreamHeader | list[tuple[Any, ...]]]:
        """Yield a ``StreamHeader`` first, then lists of rows, inside one REPEATABLE READ transaction."""
        connection = self._connect("sealpod-export")
        try:
            with connection.cursor() as setup:
                setup.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
                setup.execute("SELECT now()")
                started = setup.fetchone()
            executed_at = started[0] if started else datetime.now(UTC)
            if executed_at.tzinfo is None:
                executed_at = executed_at.replace(tzinfo=UTC)
            with connection.cursor(name="sealpod_export", withhold=False) as cursor:
                cursor.itersize = chunk_rows
                try:
                    cursor.execute(pgsql.SQL(sql))
                except psycopg.Error as exc:
                    raise SourceUnavailable(
                        f"export query failed: {_clean(exc)}", code="query_failed", status=422
                    ) from exc
                # Named cursors expose description only after the first fetch in some drivers;
                # fetch the first chunk before yielding the header.
                first = cursor.fetchmany(chunk_rows)
                yield StreamHeader(
                    executed_at=executed_at, columns=self._columns(cursor, connection)
                )
                if first:
                    yield first
                while True:
                    chunk = cursor.fetchmany(chunk_rows)
                    if not chunk:
                        break
                    yield chunk
        finally:
            try:
                connection.rollback()
            finally:
                connection.close()


def _clean(exc: Exception) -> str:
    message = str(exc).strip().splitlines()
    return message[0] if message else exc.__class__.__name__
