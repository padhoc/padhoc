"""Reports: what the agent and the approver get to see instead of rows.

Counts, distributions of low-cardinality columns, five masked examples, warnings and, for a
child snapshot, the difference with its parent. Below the workspace's k-anonymity threshold
the report carries counts only, and a preview not even those: it says the list is smaller than
the threshold. Columns computed from PII (``upper(first_name) AS fn``) are masked like PII.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from padhoc.keys import KeyType, mask_key, mask_value
from padhoc_core.catalog.schema import Catalog

MAX_DISTINCT = 50
TOP_VALUES = 20
SAMPLE_ROWS = 5
MAX_TEXT = 60


@dataclass(slots=True)
class ColumnPolicy:
    pii: bool = False
    enumerated: bool = False


def column_policies(
    catalog: Catalog | None, columns: list[str], sensitive: list[str] | None = None
) -> dict[str, ColumnPolicy]:
    """``sensitive`` names output columns the validator traced back to PII (any alias)."""
    policies = {name: ColumnPolicy(pii=name in (sensitive or [])) for name in columns}
    if catalog is None:
        return policies
    for dataset in catalog.datasets:
        for column in dataset.columns:
            if column.name in policies:
                policy = policies[column.name]
                policy.pii = policy.pii or column.pii
                policy.enumerated = policy.enumerated or column.allowed_values is not None
    return policies


@dataclass(slots=True)
class ReportBuilder:
    columns: list[str]
    key_column: str
    key_type: str
    policies: dict[str, ColumnPolicy]
    k_anonymity: int
    _counters: dict[str, Counter[str]] = field(default_factory=dict)
    _high_cardinality: set[str] = field(default_factory=set)
    _null_counts: Counter[str] = field(default_factory=Counter)
    _domains: Counter[str] = field(default_factory=Counter)
    _samples: list[dict[str, Any]] = field(default_factory=list)
    _rows: int = 0
    invalid_reasons: Counter[str] = field(default_factory=Counter)

    def __post_init__(self) -> None:
        for name in self.columns:
            if name != self.key_column and not self.policies.get(name, ColumnPolicy()).pii:
                self._counters[name] = Counter()

    def observe(self, row: dict[str, Any], normalized_key: str) -> None:
        self._rows += 1
        if self.key_type == KeyType.EMAIL and "@" in normalized_key:
            self._domains[normalized_key.rsplit("@", 1)[1]] += 1
        for name, counter in self._counters.items():
            if name in self._high_cardinality:
                continue
            value = row.get(name)
            if value is None:
                self._null_counts[name] += 1
                continue
            text = _short(value)
            counter[text] += 1
            if (
                len(counter) > MAX_DISTINCT
                and not self.policies.get(name, ColumnPolicy()).enumerated
            ):
                self._high_cardinality.add(name)
                counter.clear()
        if len(self._samples) < SAMPLE_ROWS:
            self._samples.append(self._mask(row, normalized_key))

    def _mask(self, row: dict[str, Any], normalized_key: str) -> dict[str, Any]:
        masked: dict[str, Any] = {}
        for name in self.columns:
            if name == self.key_column:
                masked[name] = mask_key(normalized_key, self.key_type)
            elif self.policies.get(name, ColumnPolicy()).pii:
                masked[name] = mask_value(row.get(name))
            else:
                value = row.get(name)
                masked[name] = None if value is None else _short(value)
        return masked

    def build(
        self,
        *,
        total_rows: int,
        invalid_rows: int,
        duplicate_rows: int,
        source_rows: int,
        warnings: list[str],
        based_on_sample: bool = False,
        sample_rows: int | None = None,
        diff: dict[str, Any] | None = None,
        withhold_counts: bool = False,
    ) -> dict[str, Any]:
        """``withhold_counts`` (previews) replaces counts below the threshold with a bound, so
        the cheapest query cannot be used to test whether a handful of people exist."""
        suppressed = total_rows < self.k_anonymity
        report: dict[str, Any] = {
            "rows": {
                "count": total_rows,
                "source_rows": source_rows,
                "invalid": invalid_rows,
                "duplicates": duplicate_rows,
                "invalid_reasons": dict(self.invalid_reasons),
            },
            "columns": list(self.columns),
            "warnings": list(warnings),
            "suppressed": suppressed,
            "based_on_sample": based_on_sample,
        }
        if sample_rows is not None:
            report["sample_rows"] = sample_rows
        if diff is not None:
            report["diff"] = diff
        if suppressed and withhold_counts and total_rows > 0:
            report["rows"] = {
                "count": None,
                "fewer_than": self.k_anonymity,
                "source_rows": None,
                "invalid": None,
                "duplicates": None,
                "invalid_reasons": {},
            }
        if suppressed:
            report["suppressed_reason"] = (
                f"fewer than {self.k_anonymity} rows: distributions and examples are withheld"
            )
            report["distributions"] = {}
            report["examples"] = []
            return report

        distributions: dict[str, Any] = {}
        for name, counter in self._counters.items():
            if name in self._high_cardinality:
                distributions[name] = {"high_cardinality": True, "nulls": self._null_counts[name]}
                continue
            if not counter:
                continue
            top = counter.most_common(TOP_VALUES)
            distributions[name] = {
                "values": [{"value": value, "count": count} for value, count in top],
                "distinct": len(counter),
                "nulls": self._null_counts[name],
                "other": sum(counter.values()) - sum(count for _, count in top),
            }
        if self._domains:
            top_domains = self._domains.most_common(10)
            distributions["_email_domain"] = {
                "values": [{"value": domain, "count": count} for domain, count in top_domains],
                "distinct": len(self._domains),
                "other": sum(self._domains.values()) - sum(count for _, count in top_domains),
            }
        report["distributions"] = distributions
        report["examples"] = list(self._samples)
        return report


def _short(value: Any) -> str:
    text = value if isinstance(value, str) else str(value)
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1] + "…"


def standard_warnings(
    *, total_rows: int, invalid_rows: int, duplicate_rows: int, source_rows: int
) -> list[str]:
    warnings: list[str] = []
    if source_rows and invalid_rows / source_rows > 0.01:
        warnings.append(
            f"{invalid_rows} of {source_rows} rows ({invalid_rows / source_rows:.1%}) have an invalid key and were dropped"
        )
    if source_rows and duplicate_rows / source_rows > 0.05:
        warnings.append(
            f"{duplicate_rows} duplicate keys ({duplicate_rows / source_rows:.1%}) were removed (first row wins)"
        )
    if total_rows == 0:
        warnings.append("the snapshot is empty")
    return warnings
