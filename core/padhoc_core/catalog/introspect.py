"""Draft a catalog from the structure of a database: views, columns and ``COMMENT ON`` texts.

Only metadata is read, never rows. The result is a *draft* the admin completes and publishes.
"""

from __future__ import annotations

import re
from typing import Any

from padhoc_core.catalog.schema import Catalog, Column, ColumnType, Dataset

_PII_HINTS = re.compile(
    r"(email|e_mail|phone|mobile|tel|name|address|street|zip|postal|iban|birth|dob|ssn|bsn|passport)",
    re.IGNORECASE,
)

_TYPE_MAP: dict[str, ColumnType] = {
    "text": "text",
    "character varying": "text",
    "character": "text",
    "citext": "text",
    "uuid": "text",
    "name": "text",
    "smallint": "integer",
    "integer": "integer",
    "bigint": "integer",
    "numeric": "number",
    "real": "number",
    "double precision": "number",
    "money": "number",
    "boolean": "boolean",
    "timestamp with time zone": "timestamp",
    "timestamp without time zone": "timestamp",
    "date": "date",
    "json": "json",
    "jsonb": "json",
    # Trino names (the part before any parameters)
    "varchar": "text",
    "char": "text",
    "tinyint": "integer",
    "double": "number",
    "decimal": "number",
    "timestamp": "timestamp",
    "array": "json",
    "map": "json",
    "row": "json",
}

VIEW_SQL = """
SELECT c.relname AS name,
       obj_description(c.oid, 'pg_class') AS comment
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %(schema)s AND c.relkind IN ('v', 'm', 'r')
ORDER BY c.relname
"""

COLUMN_SQL = """
SELECT a.attname AS name,
       format_type(a.atttypid, a.atttypmod) AS data_type,
       NOT a.attnotnull AS nullable,
       col_description(c.oid, a.attnum) AS comment
FROM pg_attribute a
JOIN pg_class c ON c.oid = a.attrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %(schema)s AND c.relname = %(name)s AND a.attnum > 0 AND NOT a.attisdropped
ORDER BY a.attnum
"""


def map_type(pg_type: str) -> ColumnType:
    base = pg_type.split("(", maxsplit=1)[0].strip().lower()
    if base.endswith("[]"):
        return "json"
    return _TYPE_MAP.get(base, "other")


def draft_from_rows(
    views: list[dict[str, Any]], columns_by_view: dict[str, list[dict[str, Any]]]
) -> Catalog:
    datasets: list[Dataset] = []
    for view in views:
        columns = [
            Column(
                name=col["name"],
                type=map_type(col["data_type"]),
                description=col.get("comment") or "",
                pii=bool(_PII_HINTS.search(col["name"])),
                nullable=bool(col.get("nullable", True)),
            )
            for col in columns_by_view.get(view["name"], [])
        ]
        datasets.append(
            Dataset(name=view["name"], description=view.get("comment") or "", columns=columns)
        )
    return Catalog(datasets=datasets)


def introspect(connection: Any, schema: str) -> Catalog:
    """``connection`` is an open psycopg connection; only catalog tables are queried."""
    with connection.cursor() as cursor:
        cursor.execute(VIEW_SQL, {"schema": schema})
        views = [{"name": row[0], "comment": row[1]} for row in cursor.fetchall()]
        columns_by_view: dict[str, list[dict[str, Any]]] = {}
        for view in views:
            cursor.execute(COLUMN_SQL, {"schema": schema, "name": view["name"]})
            columns_by_view[view["name"]] = [
                {"name": row[0], "data_type": row[1], "nullable": row[2], "comment": row[3]}
                for row in cursor.fetchall()
            ]
    return draft_from_rows(views, columns_by_view)
