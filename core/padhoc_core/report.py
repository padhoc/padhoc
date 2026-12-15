"""Reports: what the agent and the approver get to see instead of rows.

Counts, distributions of low-cardinality columns, five masked examples, warnings and, for a
child snapshot, the difference with its parent. Below the workspace's k-anonymity threshold
the report carries counts only, and a preview not even those: it says the list is smaller than
the threshold. Examples show the first character of a PII column and of the key; a column
computed from PII under a name of its own (``upper(first_name) AS fn``) shows nothing, because
first characters of ``substring(email, 2, 1)``, ``substring(email, 3, 1)``, … would spell out
the value. The validator keeps a column named like a PII column the column itself.

A preview's report is built with a ``Perturber``: every count in it moves by a little, the same
way each time the same people are counted (ADR 0013). A sealed snapshot gets two reports from
the same builder: the exact one, because the approver needs the exact file, and a perturbed one
(``agent_view``), which is all a token ever sees.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from padhoc.keys import KeyType, mask_key, mask_value
from padhoc_core.catalog.schema import Catalog
from padhoc_core.definitions.sqltext import CELL_KEY_MODULUS
from padhoc_core.disclosure import Perturber, Tally, record_key

MAX_DISTINCT = 50
TOP_VALUES = 20
SAMPLE_ROWS = 5
MAX_TEXT = 60
HIDDEN = "***"

# Keys of a sealed snapshot's stored report: the perturbed report tokens see, and the cell key
# of its rows (what a child's diff is perturbed with). The cell key is never shown to anyone.
AGENT_VIEW = "agent_view"
CELL_KEY = "_cell_key"


@dataclass(slots=True)
class ColumnPolicy:
    pii: bool = False
    enumerated: bool = False
    # Computed from PII under a name of its own: examples show nothing of it, not even null.
    hidden: bool = False


def column_policies(
    catalog: Catalog | None, columns: list[str], sensitive: list[str] | None = None
) -> dict[str, ColumnPolicy]:
    """``sensitive`` names output columns the validator traced back to PII (any alias). Those
    that are not a PII column of the catalog are hidden in examples."""
    traced = set(sensitive or [])
    policies = {name: ColumnPolicy(pii=name in traced) for name in columns}
    catalog_pii: set[str] = set()
    for dataset in catalog.datasets if catalog is not None else []:
        for column in dataset.columns:
            if column.pii:
                catalog_pii.add(column.name)
            if column.name in policies:
                policy = policies[column.name]
                policy.pii = policy.pii or column.pii
                policy.enumerated = policy.enumerated or column.allowed_values is not None
    for name, policy in policies.items():
        policy.hidden = name in traced and name not in catalog_pii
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

    def _record_key(self, raw_key: Any) -> int:
        """Record keys hash the key as the source returned it, the text SQL's
        ``CAST(key AS TEXT)`` gives, so a count made here and the same count made in SQL (a
        preview's total) get the same noise. A missing key adds nothing, as NULL does in SQL."""
        if self.perturber is None or raw_key is None:
            return 0
        return record_key(self.perturber.salt, str(raw_key))

    def _tally(self, group: str, label: str, key: int) -> None:
        if self.perturber is not None:
            self._tallies.setdefault(group, Tally()).add(label, key)

    def note_invalid(self, reason: str, raw_key: Any) -> None:
        self.invalid_reasons[reason] += 1
        key = self._record_key(raw_key)
        self._tally("dropped", "invalid", key)
        self._tally("invalid_reasons", reason, key)

    def note_duplicate(self, raw_key: Any) -> None:
        self._tally("dropped", "duplicate", self._record_key(raw_key))

    def observe(self, row: dict[str, Any], normalized_key: str | None, raw_key: Any = None) -> None:
        """``normalized_key`` is ``None`` for a row of a file of rows that names nobody."""
        self._rows += 1
        person = self._record_key(normalized_key if raw_key is None else raw_key)
        self._tally("rows", "valid", person)
        if self.key_type == KeyType.EMAIL and normalized_key and "@" in normalized_key:
            domain = normalized_key.rsplit("@", 1)[1]
            self._domains[domain] += 1
            self._tally("_email_domain", domain, person)
        for name, counter in self._counters.items():
            if name in self._high_cardinality:
                continue
            value = row.get(name)
            if value is None:
                self._null_counts[name] += 1
                self._tally("nulls", name, person)
                continue
            text = _short(value)
            counter[text] += 1
            self._tally(f"values:{name}", text, person)
            if (
                len(counter) > MAX_DISTINCT
                and not self.policies.get(name, ColumnPolicy()).enumerated
            ):
                self._high_cardinality.add(name)
                counter.clear()
        if len(self._samples) < SAMPLE_ROWS:
            self._samples.append(self._mask(row, normalized_key))

    def _published(self, group: str, label: str, true: int, perturb: bool = True) -> int:
        """The count the agent may see: perturbed when there is a perturber, exact otherwise."""
        if not perturb or self.perturber is None:
            return true
        tally = self._tallies.get(group)
        if tally is None:
            return self.perturber.count(true, 0)
        return tally.published(self.perturber, label)

    def _protected(self, count: int, key: int) -> int | None:
        """A count inside a report the agent sees (nulls, 'other', invalid rows, a reason, a
        diff), shown only the way a list is: at least k before and after the noise. Without
        this, zero stayed exactly zero and one person showed as 1 to 3, an answer about one
        person without noise."""
        assert self.perturber is not None
        if not self.perturber.shown(count, key, self.k_anonymity):
            return None
        return self.perturber.count(count, key)

    def _sub_count(self, group: str, label: str, true: int, perturb: bool = True) -> int | None:
        if not perturb or self.perturber is None:
            return true
        tally = self._tallies.get(group)
        if tally is None:
            return self._protected(true, 0)
        return self._protected(tally.counts[label], tally.keys[label])

    def _merged(self, entries: list[tuple[str, str]]) -> tuple[int, int]:
        """The true count and the cell key of several tallied groups together."""
        count = key = 0
        for group, label in entries:
            tally = self._tallies.get(group)
            if tally is not None:
                count += tally.counts[label]
                key = (key + tally.keys[label]) % CELL_KEY_MODULUS
        return count, key

    def _published_sum(self, entries: list[tuple[str, str]]) -> int:
        """A perturbed count for several tallied groups together."""
        if self.perturber is None:
            return 0
        count, key = self._merged(entries)
        return self.perturber.count(count, key)

    @property
    def examples(self) -> list[dict[str, Any]]:
        """The masked examples gathered so far, whatever the threshold says about showing them."""
        return list(self._samples)

    @property
    def cell_key(self) -> int:
        """The cell key of the valid rows (zero without a perturber). Never published."""
        return self._merged([("rows", "valid")])[1]

    def published_counts(
        self, *, valid: int, invalid: int, duplicates: int
    ) -> tuple[int, int | None, int | None]:
        """The list's count (the list is withheld below k as a whole), and the rows dropped as
        invalid or duplicate, each withheld below k on its own."""
        return (
            self._published("rows", "valid", valid),
            self._sub_count("dropped", "invalid", invalid),
            self._sub_count("dropped", "duplicate", duplicates),
        )

    def published_source_rows(self, true: int) -> int:
        """Every row the source returned, valid or not: the same people, so the same noise, as
        the SQL count a preview publishes."""
        if self.perturber is None:
            return true
        return self._published_sum(
            [("rows", "valid"), ("dropped", "invalid"), ("dropped", "duplicate")]
        )

    def _mask(self, row: dict[str, Any], normalized_key: str | None) -> dict[str, Any]:
        masked: dict[str, Any] = {}
        for name in self.columns:
            policy = self.policies.get(name, ColumnPolicy())
            if name == self.key_column:
                masked[name] = mask_key(normalized_key, self.key_type)
            elif policy.hidden:
                masked[name] = HIDDEN
            elif policy.pii:
                masked[name] = mask_value(row.get(name))
            else:
                value = row.get(name)
                masked[name] = None if value is None else _short(value)
        return masked

    def build(
        self,
        *,
        total_rows: int,
        invalid_rows: int | None,
        duplicate_rows: int | None,
        source_rows: int,
        warnings: list[str],
        based_on_sample: bool = False,
        diff: dict[str, Any] | None = None,
        withhold_counts: bool = False,
        true_rows: int | None = None,
        perturb: bool = True,
    ) -> dict[str, Any]:
        """``withhold_counts`` (what agents see) replaces counts below the threshold with a
        bound, so the cheapest query cannot be used to test whether a handful of people exist;
        an empty list looks the same as a small one. ``true_rows`` is the exact count when
        ``total_rows`` was perturbed: the list is shown when both are at least k
        (``Perturber.shown``). ``perturb`` (the default) uses the perturber when there is one;
        ``False`` builds the exact report for people.

        A perturbed report shows only values held by at least k people (the rest go to
        ``other``) and not the number of distinct values; a count inside it below k is null,
        and a reason for invalid rows below k is left out."""
        perturb = perturb and self.perturber is not None
        decided_on = total_rows if true_rows is None else true_rows
        suppressed = min(decided_on, total_rows) < self.k_anonymity
        reasons: dict[str, int] = {}
        for reason, count in self.invalid_reasons.items():
            shown = self._sub_count("invalid_reasons", reason, count, perturb)
            if shown is not None:
                reasons[reason] = shown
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
        if perturb:
            report["perturbed"] = True
        if diff is not None:
            report["diff"] = diff
        if suppressed and withhold_counts:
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
            nulls = self._sub_count("nulls", name, self._null_counts[name], perturb)
            if name in self._high_cardinality:
                distributions[name] = {"high_cardinality": True, "nulls": nulls}
                continue
            if not counter:
                continue
            distributions[name] = {
                **self._distribution(counter, f"values:{name}", TOP_VALUES, perturb),
                "nulls": nulls,
            }
        if self._domains:
            distributions["_email_domain"] = self._distribution(
                self._domains, "_email_domain", 10, perturb
            )
        report["distributions"] = distributions
        report["examples"] = list(self._samples)
        return report

    def _distribution(
        self, counter: Counter[str], group: str, top: int, perturb: bool
    ) -> dict[str, Any]:
        ranked = counter.most_common()
        if perturb:
            # A value held by fewer than k people would describe them: it goes to 'other'.
            shown = [
                (value, count)
                for value, count in ranked
                if count >= self.k_anonymity
                and self._published(group, value, count) >= self.k_anonymity
            ][:top]
        else:
            shown = ranked[:top]
        kept = {value for value, _ in shown}
        rest = [value for value in counter if value not in kept]
        if perturb:
            return {
                "values": [
                    {"value": value, "count": self._published(group, value, count)}
                    for value, count in shown
                ],
                "distinct": None,
                "other": self._protected(*self._merged([(group, value) for value in rest])),
            }
        return {
            "values": [{"value": value, "count": count} for value, count in shown],
            "distinct": len(counter),
            "other": sum(counter[value] for value in rest),
        }

    def agent_view(
        self,
        *,
        valid_rows: int,
        invalid_rows: int,
        duplicate_rows: int,
        source_rows: int,
        warnings: list[str],
        diff: dict[str, Any] | None,
        parent_cell_key: int | None,
    ) -> dict[str, Any]:
        """A sealed snapshot's report for tokens (ADR 0013): every count perturbed by the cell
        key of the people behind it, values held by fewer than k people folded into 'other',
        and below k only a bound. ``warnings`` are the validator's (they quote no counts)."""
        assert self.perturber is not None, "an agent view needs a perturber"
        perturber = self.perturber
        valid, invalid, duplicates = self.published_counts(
            valid=valid_rows, invalid=invalid_rows, duplicates=duplicate_rows
        )
        published_source = self.published_source_rows(source_rows)
        notes = list(warnings)
        small = min(valid_rows, valid) < self.k_anonymity
        if not small:  # the standard warnings quote counts
            notes += standard_warnings(
                total_rows=valid,
                invalid_rows=invalid,
                duplicate_rows=duplicates,
                source_rows=published_source,
            )
        agent_diff: dict[str, Any] | None = None
        if diff is not None:
            # Who entered and who left cannot be enumerated here, so their cell keys are derived
            # from the two snapshots' cell keys: the same two sets of people, the same noise.
            parent = parent_cell_key if parent_cell_key is not None else diff["parent_id"]
            agent_diff = {"parent_id": diff["parent_id"]}
            for name in ("added", "removed", "unchanged"):
                key = perturber.derive("diff", name, self.cell_key, str(parent))
                agent_diff[name] = None if small else self._protected(int(diff[name]), key)
        return self.build(
            total_rows=valid,
            invalid_rows=invalid,
            duplicate_rows=duplicates,
            source_rows=published_source,
            warnings=notes,
            diff=agent_diff,
            withhold_counts=True,
            true_rows=valid_rows,
        )


def _short(value: Any) -> str:
    text = value if isinstance(value, str) else str(value)
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1] + "…"


def standard_warnings(
    *, total_rows: int, invalid_rows: int | None, duplicate_rows: int | None, source_rows: int
) -> list[str]:
    """Warnings that quote counts; a count withheld below k (None) gives no warning."""
    warnings: list[str] = []
    if source_rows and invalid_rows is not None and invalid_rows / source_rows > 0.01:
        warnings.append(
            f"{invalid_rows} of {source_rows} rows ({invalid_rows / source_rows:.1%}) have an invalid key and were dropped"
        )
    if source_rows and duplicate_rows is not None and duplicate_rows / source_rows > 0.05:
        warnings.append(
            f"{duplicate_rows} duplicate keys ({duplicate_rows / source_rows:.1%}) were removed (first row wins)"
        )
    if total_rows == 0:
        warnings.append("the snapshot is empty")
    return warnings
