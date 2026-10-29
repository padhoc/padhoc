"""Postgres → Arrow type mapping used for Parquet output and the manifest schema.

Numeric values are written as strings so nothing is lost; timestamps as microseconds in UTC;
JSON and arrays as JSON text. Anything unknown becomes a string via ``str()``. The manifest
records both the database type and the Arrow type of every column.
"""

from __future__ import annotations

import datetime as dt
import decimal
import json
import uuid
from typing import Any

import pyarrow as pa

_ARROW_NAMES: dict[str, str] = {
    "int2": "int64",
    "int4": "int64",
    "int8": "int64",
    "oid": "int64",
    "float4": "float64",
    "float8": "float64",
    "numeric": "string",
    "money": "string",
    "bool": "bool",
    "text": "string",
    "varchar": "string",
    "bpchar": "string",
    "citext": "string",
    "name": "string",
    "uuid": "string",
    "date": "date32",
    "timestamp": "timestamp[us]",
    "timestamptz": "timestamp[us, tz=UTC]",
    "json": "string",
    "jsonb": "string",
}


def arrow_type_name(db_type: str) -> str:
    base = db_type.lower()
    if base.startswith("_"):  # array types are named _int4 etc.
        return "string"
    return _ARROW_NAMES.get(base, "string")


_TRINO_ARROW_NAMES: dict[str, str] = {
    "tinyint": "int64",
    "smallint": "int64",
    "integer": "int64",
    "bigint": "int64",
    "real": "float64",
    "double": "float64",
    "boolean": "bool",
    "date": "date32",
}


def trino_arrow_type_name(db_type: str) -> str:
    """Trino type names carry parameters: ``varchar(255)``, ``timestamp(3) with time zone``,
    ``decimal(10,2)``, ``array(varchar)``. Decimals, arrays, maps and rows become strings."""
    text = db_type.lower().strip()
    base = text.split("(", maxsplit=1)[0].strip()
    if base == "timestamp":
        return "timestamp[us, tz=UTC]" if "with time zone" in text else "timestamp[us]"
    return _TRINO_ARROW_NAMES.get(base, "string")


def arrow_type(name: str) -> pa.DataType:
    match name:
        case "int64":
            return pa.int64()
        case "float64":
            return pa.float64()
        case "bool":
            return pa.bool_()
        case "date32":
            return pa.date32()
        case "timestamp[us]":
            return pa.timestamp("us")
        case "timestamp[us, tz=UTC]":
            return pa.timestamp("us", tz="UTC")
        case _:
            return pa.string()


def convert(value: Any, arrow_name: str) -> Any:
    """Coerce a database value to the Python type pyarrow expects for ``arrow_name``."""
    if value is None:
        return None
    match arrow_name:
        case "int64":
            return int(value)
        case "float64":
            return float(value)
        case "bool":
            return bool(value)
        case "date32":
            return value if isinstance(value, dt.date) else dt.date.fromisoformat(str(value))
        case "timestamp[us]":
            return (
                value if isinstance(value, dt.datetime) else dt.datetime.fromisoformat(str(value))
            )
        case "timestamp[us, tz=UTC]":
            if isinstance(value, dt.datetime):
                return value if value.tzinfo else value.replace(tzinfo=dt.UTC)
            return dt.datetime.fromisoformat(str(value))
        case _:
            return to_text(value)


def to_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, decimal.Decimal | int | float):
        return str(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, dt.datetime | dt.date | dt.time):
        return value.isoformat()
    if isinstance(value, bytes | bytearray | memoryview):
        return bytes(value).hex()
    if isinstance(value, dict | list | tuple):
        return json.dumps(value, ensure_ascii=False, default=to_text)
    return str(value)


def schema_for(columns: list[tuple[str, str]]) -> pa.Schema:
    return pa.schema(
        [pa.field(name, arrow_type(arrow_name), nullable=True) for name, arrow_name in columns]
    )
