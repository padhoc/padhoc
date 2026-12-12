"""Statistical disclosure control: every number the model sees describes at least k people and
is perturbed the same way every time the same people are counted (ADR 0013).

This is the cell key method that statistics offices use for table builders. Each person has a
record key, a 32-bit number from a salted hash of their key; a cell's key is the sum of its
people's record keys. The noise is a function of the cell key, so asking again, or asking the
same thing in other words, gives the same answer and nothing averages away, while two lists
that differ by one person get unrelated noise, so subtracting them reveals nothing reliable.

- Counts move by at most ``COUNT_SPREAD``.
- Totals move by up to the largest single contribution in the cell, so no one person's value
  can be read back; a total where the two largest contributions make up more than
  ``DOMINANCE_SHARE`` of the cell is withheld.
- A cell with fewer than k people is withheld.

This is not a formal differential-privacy guarantee: many different trackers can still chip
away at a cell. Rate limits and the audit log stay the backstop.
"""

from __future__ import annotations

import hashlib
import hmac
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.definitions.questions import CompiledQuestion
from padhoc_core.definitions.sqltext import CELL_KEY_MODULUS

COUNT_SPREAD = 2
DOMINANCE_SHARE = 0.8
MAX_CELLS = 200


def record_key(salt: str, text: str) -> int:
    """The same number ``Dialect.record_key`` computes in SQL: md5 hex digits 9-16."""
    return int(hashlib.md5((salt + text).encode("utf-8")).hexdigest()[8:16], 16)  # noqa: S324


@dataclass(frozen=True, slots=True)
class Perturber:
    salt: str
    count_spread: int = COUNT_SPREAD
    dominance_share: float = DOMINANCE_SHARE

    @classmethod
    def for_workspace(cls, keyring: WorkspaceKeyring) -> Perturber:
        salt = hmac.new(keyring.hmac_key, b"padhoc/cell-key/v1", hashlib.sha256).hexdigest()
        return cls(salt=salt[:32])

    def uniform(self, cell_key: int, label: str) -> float:
        digest = hmac.new(
            self.salt.encode("ascii"), f"{cell_key}:{label}".encode(), hashlib.sha256
        ).digest()
        return int.from_bytes(digest[:8], "big") / 2**64

    def count(self, true: int, cell_key: int) -> int:
        """A non-zero count moves by up to ``count_spread`` and never reaches zero. The noise
        depends on the cell key alone: one set of people gets one value, whatever it is called,
        so two names for the same people cannot be averaged against each other."""
        if true <= 0:
            return 0
        spread = self.count_spread
        noise = int(self.uniform(cell_key, "count") * (2 * spread + 1)) - spread
        return max(1, true + noise)

    def shown(self, true: int, cell_key: int, k: int) -> bool:
        """Whether a count of people may be published: at least k of them, and at least k
        after the noise. Decided on the exact count alone, the step from k-1 to k people would
        always show, so a set tuned to k-1 people would tell for certain whether one more
        person matched; decided on the noisy count alone, fewer than k could show."""
        return true >= k and self.count(true, cell_key) >= k

    def derive(self, *parts: int | str) -> int:
        """A cell key for a set described by other cell keys (who entered a list between two
        snapshots), when its own people cannot be enumerated."""
        text = ":".join(str(part) for part in parts)
        digest = hmac.new(self.salt.encode("ascii"), text.encode(), hashlib.sha256).digest()
        return int.from_bytes(digest[:4], "big") % CELL_KEY_MODULUS

    def total(self, true: float, largest: float, cell_key: int, label: str) -> float:
        """A total moves by up to the largest single contribution."""
        return true + (2 * self.uniform(cell_key, label) - 1) * abs(largest)

    def dominated(self, top_two: float, absolute_total: float) -> bool:
        return absolute_total > 0 and top_two > self.dominance_share * absolute_total


@dataclass(slots=True)
class Tally:
    """Counts with their cell keys, for reports built in Python (previews)."""

    counts: Counter[str] = field(default_factory=Counter)
    keys: Counter[str] = field(default_factory=Counter)

    def add(self, label: str, key: int) -> None:
        self.counts[label] += 1
        self.keys[label] = (self.keys[label] + key) % CELL_KEY_MODULUS

    def published(self, perturber: Perturber, label: str) -> int:
        return perturber.count(self.counts[label], self.keys[label])


def protect_cells(
    compiled: CompiledQuestion,
    columns: list[str],
    rows: list[tuple[Any, ...]],
    *,
    perturber: Perturber,
    k: int,
) -> dict[str, Any]:
    """Turn raw cells into what the agent may see.

    A group with no people and a group with fewer than k look the same: both are left out, and
    nothing says how many were left out, because that number would tell whether a small group
    exists (a question without dimensions always returns one row, even for nobody)."""
    cells: list[dict[str, Any]] = []
    withheld_values = 0
    for row in rows:
        raw = dict(zip(columns, row, strict=True))
        people = int(raw.get("__people") or 0)
        cell_key = int(raw.get("__ck") or 0)
        if not perturber.shown(people, cell_key, k):
            continue
        cell: dict[str, Any] = {}
        for index, dimension in enumerate(compiled.dimensions):
            cell[dimension.name] = _dimension_value(raw.get(f"__d{index}"), dimension.grain)
        for measure in compiled.measures:
            value = _measure_value(
                measure.kind, measure.value, measure.name, raw, cell_key, perturber, k
            )
            if value is None and measure.kind != "people":
                withheld_values += 1
            cell[measure.name] = value
        cells.append(cell)
    cells.sort(key=lambda c: tuple(_sort_key(c[d.name]) for d in compiled.dimensions))
    truncated = len(cells) > MAX_CELLS
    return {
        "columns": [d.name for d in compiled.dimensions] + [m.name for m in compiled.measures],
        "cells": cells[:MAX_CELLS],
        "withheld": f"groups with fewer than {k} people are not shown",
        "withheld_values": withheld_values,
        "truncated": truncated,
        "protection": {
            "min_people": k,
            "count_noise": f"±{perturber.count_spread}",
            "totals": "move by up to the largest single contribution; withheld when two "
            f"people make up more than {int(perturber.dominance_share * 100)}%",
        },
    }


def _measure_value(
    kind: str,
    value_index: int | None,
    name: str,
    raw: dict[str, Any],
    cell_key: int,
    perturber: Perturber,
    k: int,
) -> int | float | None:
    if kind == "people":
        return perturber.count(int(raw["__people"]), cell_key)
    if kind == "rows":
        total = float(raw.get("__rows_sum") or 0)
        if perturber.dominated(float(raw.get("__rows_top2") or 0), total):
            return None
        noisy = perturber.total(total, float(raw.get("__rows_top1") or 0), cell_key, name)
        return max(0, round(noisy))
    index = value_index
    count = int(raw.get(f"__n{index}") or 0)
    if not perturber.shown(count, cell_key, k):
        return None
    total = float(raw.get(f"__s{index}") or 0)
    absolute = float(raw.get(f"__a{index}") or 0)
    if perturber.dominated(float(raw.get(f"__t{index}") or 0), absolute):
        return None
    noisy = perturber.total(total, float(raw.get(f"__m{index}") or 0), cell_key, name)
    if kind == "sum":
        return round(noisy, 2)
    divisor = perturber.count(count, cell_key)
    return round(noisy / divisor, 2) if divisor else None


def _dimension_value(value: Any, grain: str | None) -> Any:
    if isinstance(value, Decimal):
        return float(value) if value % 1 else int(value)
    if isinstance(value, datetime | date):
        day = value.date() if isinstance(value, datetime) else value
        if grain == "year":
            return f"{day.year}"
        if grain == "quarter":
            return f"{day.year}-Q{(day.month - 1) // 3 + 1}"
        if grain == "month":
            return f"{day.year}-{day.month:02d}"
        return day.isoformat()
    return value


def _sort_key(value: Any) -> tuple[int, Any]:
    return (1, 0) if value is None else (0, value)
