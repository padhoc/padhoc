"""Reports: what the agent and the approver get to see instead of rows.

Counts, distributions of low-cardinality columns, five masked examples, warnings and, for a
child snapshot, the difference with its parent. Below the workspace's k-anonymity threshold
the report carries counts only, and a preview not even those: it says the list is smaller than
the threshold. Columns computed from PII (``upper(first_name) AS fn``) are masked like PII.

A preview's report is built with a ``Perturber``: every count in it moves by a little, the same
way each time the same people are counted (ADR 0013). A sealed snapshot's report is exact,
because the approver needs the exact file.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from padhoc.keys import KeyType, mask_key, mask_value
from padhoc_core.catalog.schema import Catalog
from padhoc_core.disclosure import Perturber, Tally, record_key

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
    perturber: Perturber | None = None
    _counters: dict[str, Counter[str]] = field(default_factory=dict)
    _high_cardinality: set[str] = field(default_factory=set)
    _null_counts: Counter[str] = field(default_factory=Counter)
    _domains: Counter[str] = field(default_factory=Counter)
    _samples: list[dict[str, Any]] = field(default_factory=list)
    _rows: int = 0
    invalid_reasons: Counter[str] = field(default_factory=Counter)
    # Cell keys for perturbed counts (previews only).
    _tallies: dict[str, Tally] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in self.columns:
            if name != self.key_column and not self.policies.get(name, ColumnPolicy()).pii:
                self._counters[name] = Counter()

    def _tally(self, group: str, label: str, key_text: str) -> None:
        if self.perturber is None:
            return
        tally = self._tallies.setdefault(group, Tally())
        tally.add(label, record_key(self.perturber.salt, key_text))

    def note_invalid(self, reason: str, raw_key: Any) -> None:
        self.invalid_reasons[reason] += 1
        self._tally("dropped", "invalid", str(raw_key))
        self._tally("invalid_reasons", reason, str(raw_key))

    def note_duplicate(self, normalized_key: str) -> None:
        self._tally("dropped", "duplicate", normalized_key)

    def observe(self, row: dict[str, Any], normalized_key: str) -> None:
        self._rows += 1
        self._tally("rows", "valid", normalized_key)
        if self.key_type == KeyType.EMAIL and "@" in normalized_key:
            domain = normalized_key.rsplit("@", 1)[1]
            self._domains[domain] += 1
            self._tally("_email_domain", domain, normalized_key)
        for name, counter in self._counters.items():
            if name in self._high_cardinality:
                continue
            value = row.get(name)
            if value is None:
                self._null_counts[name] += 1
                self._tally("nulls", name, normalized_key)
                continue
            text = _short(value)
            counter[text] += 1
            self._tally(f"values:{name}", text, normalized_key)
            if (
                len(counter) > MAX_DISTINCT
                and not self.policies.get(name, ColumnPolicy()).enumerated
            ):
                self._high_cardinality.add(name)
                counter.clear()
        if len(self._samples) < SAMPLE_ROWS:
            self._samples.append(self._mask(row, normalized_key))

    def _published(self, group: str, label: str, true: int) -> int:
        """The count the agent may see: perturbed in previews, exact otherwise."""
        if self.perturber is None:
            return true
        tally = self._tallies.get(group)
        if tally is None:
            return true
        return tally.published(self.perturber, label, f"{group}:{label}")

    def _published_sum(self, group: str, labels: list[str]) -> int:
        """A perturbed count for several values together (the 'other' bucket)."""
        if self.perturber is None or group not in self._tallies:
            return 0
        tally = self._tallies[group]
        merged = Tally()
        for label in labels:
            merged.counts["all"] += tally.counts[label]
            merged.keys["all"] = (merged.keys["all"] + tally.keys[label]) % 2**32
        return merged.published(self.perturber, "all", f"{group}:other")

    def published_counts(
        self, *, valid: int, invalid: int, duplicates: int
    ) -> tuple[int, int, int]:
        return (
            self._published("rows", "valid", valid),
            self._published("dropped", "invalid", invalid),
            self._published("dropped", "duplicate", duplicates),
        )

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
        true_rows: int | None = None,
    ) -> dict[str, Any]:
        """``withhold_counts`` (previews) replaces counts below the threshold with a bound, so
        the cheapest query cannot be used to test whether a handful of people exist.
        ``true_rows`` is the exact count when ``total_rows`` was perturbed: the threshold is
        decided on it."""
        decided_on = total_rows if true_rows is None else true_rows
        suppressed = decided_on < self.k_anonymity
        reasons = {
            reason: self._published("invalid_reasons", reason, count)
            for reason, count in self.invalid_reasons.items()
        }
        report: dict[str, Any] = {
            "rows": {
                "count": total_rows,
                "source_rows": source_rows,
                "invalid": invalid_rows,
                "duplicates": duplicate_rows,
                "invalid_reasons": reasons,
            },
            "columns": list(self.columns),
            "warnings": list(warnings),
            "suppressed": suppressed,
            "based_on_sample": based_on_sample,
        }
        if self.perturber is not None:
            report["perturbed"] = True
        if sample_rows is not None:
            report["sample_rows"] = sample_rows
        if diff is not None:
            report["diff"] = diff
        if suppressed and withhold_counts and decided_on > 0:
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
            nulls = self._published("nulls", name, self._null_counts[name])
            if name in self._high_cardinality:
                distributions[name] = {"high_cardinality": True, "nulls": nulls}
                continue
            if not counter:
                continue
            top = counter.most_common(TOP_VALUES)
            rest = [value for value in counter if value not in dict(top)]
            group = f"values:{name}"
            distributions[name] = {
                "values": [
                    {"value": value, "count": self._published(group, value, count)}
                    for value, count in top
                ],
                "distinct": len(counter),
                "nulls": nulls,
                "other": (
                    self._published_sum(group, rest)
                    if self.perturber is not None
                    else sum(counter.values()) - sum(count for _, count in top)
                ),
            }
        if self._domains:
            top_domains = self._domains.most_common(10)
            rest = [domain for domain in self._domains if domain not in dict(top_domains)]
            distributions["_email_domain"] = {
                "values": [
                    {"value": domain, "count": self._published("_email_domain", domain, count)}
                    for domain, count in top_domains
                ],
                "distinct": len(self._domains),
                "other": (
                    self._published_sum("_email_domain", rest)
                    if self.perturber is not None
                    else sum(self._domains.values()) - sum(count for _, count in top_domains)
                ),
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
