"""SQL fragments in the source's dialect. Identifiers come from the catalog (lowercase, checked);
values are always rendered as literals here, never pasted."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, date, datetime

# Each person's record key is a 32-bit number from a salted hash of their key; a cell's key is
# the sum of its people's record keys modulo this.
CELL_KEY_MODULUS = 2**32


@dataclass(frozen=True, slots=True)
class Dialect:
    name: str  # "postgres" or "trino"

    @property
    def trino(self) -> bool:
        return self.name == "trino"

    def string(self, value: str) -> str:
        return "'" + value.replace("'", "''") + "'"

    def number(self, value: float | int) -> str:
        if isinstance(value, bool) or not math.isfinite(float(value)):
            raise ValueError(f"{value!r} is not a number")
        if isinstance(value, int) or float(value).is_integer():
            return str(int(value))
        return repr(float(value))

    def boolean(self, value: bool) -> str:
        return "TRUE" if value else "FALSE"

    def date(self, value: date) -> str:
        return f"CAST({self.string(value.isoformat())} AS DATE)"

    def timestamp(self, value: datetime) -> str:
        """A value without an offset is a wall-clock time, compared as the column stores it.
        One with an offset is an instant: it keeps its zone (in UTC, the form both dialects
        cast), as ``:asof`` does, instead of losing the offset."""
        if value.tzinfo is None:
            return f"CAST({self.string(value.strftime('%Y-%m-%d %H:%M:%S'))} AS TIMESTAMP)"
        text = value.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        if self.trino:
            return f"CAST({self.string(text + ' UTC')} AS TIMESTAMP WITH TIME ZONE)"
        return f"CAST({self.string(text + '+00:00')} AS TIMESTAMPTZ)"

    def text(self, expression: str) -> str:
        return f"CAST({expression} AS {'VARCHAR' if self.trino else 'TEXT'})"

    def interval(self, duration: str) -> str:
        """``30d``, ``12w``, ``6m``, ``1y`` as an interval literal."""
        amount, unit = int(duration[:-1]), duration[-1]
        if unit == "w":
            amount, unit = amount * 7, "d"
        word = {"d": "day", "m": "month", "y": "year"}[unit]
        if self.trino:
            return f"INTERVAL '{amount}' {word.upper()}"
        return f"INTERVAL '{amount} {word}s'"

    def within(self, column: str, duration: str) -> str:
        """Rows whose time falls in the period that ends at :asof."""
        return f"({column} >= :asof - {self.interval(duration)} AND {column} <= :asof)"

    def truncate(self, grain: str, column: str) -> str:
        return f"DATE_TRUNC({self.string(grain)}, {column})"

    def record_key(self, expression: str, salt: str) -> str:
        """A 32-bit number from ``md5(salt || key)``: hex digits 9-16, as Python's
        ``disclosure.record_key`` computes them."""
        if self.trino:
            hashed = f"LOWER(TO_HEX(MD5(TO_UTF8({self.string(salt)} || {self.text(expression)}))))"
            return f"FROM_BASE(SUBSTR({hashed}, 9, 8), 16)"
        hashed = f"MD5({self.string(salt)} || {self.text(expression)})"
        return f"CAST(CAST('x' || SUBSTRING({hashed} FROM 9 FOR 8) AS BIT(32)) AS BIGINT)"


def duration_words(duration: str) -> str:
    amount, unit = int(duration[:-1]), duration[-1]
    word = {"d": "day", "w": "week", "m": "month", "y": "year"}[unit]
    return f"{amount} {word}{'' if amount == 1 else 's'}"
