"""Files of rows (ADR 0016) when they are previewed and sealed: which rows stay, whose they are,
and what an agent may be told about them.

A row's contributor is the person its key names, or the row itself when it names nobody. A
person with twelve rows contributes twelve to the number of rows and one to the number of
people. So the number of people is perturbed as a count (ADR 0013), and the number of rows as
a total: it moves by up to the largest contribution and is withheld when two contributors make
up most of it. A count of rows perturbed by ±2 would tell how many rows one person has.

The contributor's text is the key as the source returned it, as for a list, or ``row:`` and the
row column when there is no key; SQL (``count_sql``) and Python (``record_text``) write the same
text, so a preview and the sealed file give the same people the same noise.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from padhoc.keys import KeyType, normalize_key
from padhoc_core.catalog.schema import Catalog
from padhoc_core.definitions.rows import RowFile
from padhoc_core.definitions.sqltext import CELL_KEY_MODULUS, Dialect
from padhoc_core.disclosure import Perturber, record_key
from padhoc_core.report import ReportBuilder, column_policies

ROW_MARK = "row:"
DISTRIBUTIONS_WITHHELD = (
    "a file of rows publishes no distributions to agents: ask analyze about the dataset"
)


def record_text(raw_key: Any, row_value: Any) -> str:
    """Who a row is counted as: its key as the source returned it, or the row itself."""
    if raw_key is None or raw_key == "":
        return ROW_MARK + str(row_value)
    return str(raw_key)


def record_sql(dialect: Dialect, qualifier: str, key_column: str, row_column: str) -> str:
    """``record_text`` in SQL."""
    key = f"NULLIF({dialect.text(f'{qualifier}.{key_column}')}, '')"
    row = f"{dialect.string(ROW_MARK)} || {dialect.text(f'{qualifier}.{row_column}')}"
    return f"COALESCE({key}, {row})"


@dataclass(frozen=True, slots=True)
class RowCounts:
    """Exact numbers about a file's contributors. Never shown to an agent as they are."""

    people: int  # contributors: named people, and rows that name nobody
    rows: int
    largest: int  # the most rows one contributor has
    top_two: int  # the rows of the two largest contributors together
    cell_key: int

    @classmethod
    def from_contributions(cls, contributions: Counter[str], salt: str) -> RowCounts:
        ranked = sorted(contributions.values(), reverse=True)
        key = 0
        for text in contributions:
            key = (key + record_key(salt, text)) % CELL_KEY_MODULUS
        return cls(
            people=len(ranked),
            rows=sum(ranked),
            largest=ranked[0] if ranked else 0,
            top_two=sum(ranked[:2]),
            cell_key=key,
        )

    def published(self, perturber: Perturber, k: int) -> tuple[int | None, int | None]:
        """(people, rows) as an agent may see them; both ``None`` below k people, and rows
        ``None`` when two contributors make up most of them. Rows are never shown below the
        people shown: every person has a row."""
        if not perturber.shown(self.people, self.cell_key, k):
            return None, None
        people = perturber.count(self.people, self.cell_key)
        if perturber.dominated(self.top_two, self.rows):
            return people, None
        noisy = perturber.total(self.rows, self.largest, self.cell_key, "rows")
        return people, max(people, round(noisy))


def count_sql(
    resolved: str, *, key_column: str, row_column: str, dialect: Dialect, salt: str
) -> str:
    """One statement over a validated file of rows: its contributors, its rows, the largest
    contribution, the two largest together, and the cell key. ``RowCounts`` reads the row."""
    who = record_sql(dialect, "padhoc_rows", key_column, row_column)
    record = dialect.record_key("padhoc_per.who", salt)
    return (
        "SELECT COUNT(*), COALESCE(SUM(n), 0), COALESCE(MAX(n), 0), "
        "COALESCE(SUM(CASE WHEN place <= 2 THEN n ELSE 0 END), 0), "
        f"COALESCE(SUM(rk), 0) % {CELL_KEY_MODULUS} "
        "FROM (SELECT n, rk, ROW_NUMBER() OVER (ORDER BY n DESC) AS place "
        f"FROM (SELECT padhoc_per.n AS n, {record} AS rk "
        f"FROM (SELECT {who} AS who, COUNT(*) AS n FROM ({resolved}) AS padhoc_rows "
        "GROUP BY 1) AS padhoc_per) AS padhoc_each) AS padhoc_ranked"
    )


def counts_from_row(row: tuple[Any, ...] | None) -> RowCounts:
    if not row:
        return RowCounts(0, 0, 0, 0, 0)
    people, rows, largest, top_two, key = (int(value or 0) for value in row)
    return RowCounts(people, rows, largest, top_two, key)


@dataclass(slots=True)
class RowFileProcessor:
    """Feed a file's rows in; get the rows that stay out, with their normalized key and its
    digest (both ``None`` for a row that names nobody), or ``None`` when a row is dropped: a
    second row with the same row column, or a key that is present and invalid."""

    columns: list[str]
    key_column: str
    row_column: str
    key_type: str
    default_country: str | None
    digest: Callable[[str], bytes]
    report: ReportBuilder
    source_rows: int = 0
    valid_rows: int = 0
    invalid_rows: int = 0
    duplicate_rows: int = 0
    unnamed_rows: int = 0
    contributions: Counter[str] = field(default_factory=Counter)
    people: set[bytes] = field(default_factory=set)
    _seen: set[Any] = field(default_factory=set)
    _key_index: int = -1
    _row_index: int = -1

    def __post_init__(self) -> None:
        for name in (self.key_column, self.row_column):
            if name not in self.columns:
                raise ValueError(f"column {name!r} is not in the result")
        self._key_index = self.columns.index(self.key_column)
        self._row_index = self.columns.index(self.row_column)

    def process(
        self, row: tuple[Any, ...]
    ) -> tuple[dict[str, Any], str | None, bytes | None] | None:
        self.source_rows += 1
        row_value = row[self._row_index]
        if row_value in self._seen:
            self.duplicate_rows += 1
            return None
        self._seen.add(row_value)
        raw_key = row[self._key_index]
        record = dict(zip(self.columns, row, strict=True))
        if raw_key is None or raw_key == "":
            record[self.key_column] = None
            self.unnamed_rows += 1
            self.valid_rows += 1
            self.contributions[record_text(None, row_value)] += 1
            self.report.observe(record, None)
            return record, None, None
        normalized = normalize_key(
            raw_key, KeyType(self.key_type), default_country=self.default_country
        )
        if not normalized.valid or normalized.value is None:
            self.invalid_rows += 1
            self.report.note_invalid(normalized.reason or "invalid", raw_key)
            return None
        digest = self.digest(normalized.value)
        self.people.add(digest)
        record[self.key_column] = normalized.value
        self.valid_rows += 1
        self.contributions[record_text(raw_key, row_value)] += 1
        self.report.observe(record, normalized.value, raw_key)
        return record, normalized.value, digest


def file_processor(
    rows: RowFile,
    names: list[str],
    *,
    catalog: Catalog | None,
    key_column: str,
    key_type: str,
    default_country: str | None,
    digest: Callable[[str], bytes],
    sensitive: list[str],
    k: int,
) -> RowFileProcessor:
    """A processor whose exact report covers only the columns that leave."""
    leaving = [name for name in names if name not in rows.hidden]
    return RowFileProcessor(
        columns=names,
        key_column=key_column,
        row_column=rows.row_column,
        key_type=key_type,
        default_country=default_country,
        digest=digest,
        report=ReportBuilder(
            columns=leaving,
            key_column=key_column,
            key_type=key_type,
            policies=column_policies(catalog, leaving, sensitive),
            k_anonymity=k,
        ),
    )


def manifest_grain(rows: RowFile, names: list[str]) -> dict[str, Any]:
    """What one row of a file is, for its manifest (spec 1.1)."""
    return {
        "per": "row",
        "dataset": rows.dataset,
        "row_column": rows.row_column,
        "columns": [name for name in names if name not in rows.hidden],
    }


def row_warnings(processor: RowFileProcessor) -> list[str]:
    """Warnings that quote exact counts: for the approver, never for an agent."""
    warnings: list[str] = []
    seen = processor.source_rows
    if seen and processor.invalid_rows / seen > 0.01:
        warnings.append(
            f"{processor.invalid_rows} of {seen} rows "
            f"({processor.invalid_rows / seen:.1%}) have an invalid key and were dropped"
        )
    if processor.duplicate_rows:
        warnings.append(
            f"{processor.duplicate_rows} rows were dropped because an earlier row had the same "
            f"{processor.row_column} (first row wins)"
        )
    if processor.valid_rows == 0:
        warnings.append("the file is empty")
    return warnings


def exact_report(
    processor: RowFileProcessor,
    *,
    warnings: list[str],
    diff: dict[str, Any] | None,
    hidden: list[str],
) -> dict[str, Any]:
    """What the approver sees: exact numbers, distributions of the rows, masked examples of the
    columns that leave, and which columns stay inside."""
    contributors = len(processor.people) + processor.unnamed_rows
    report = processor.report.build(
        total_rows=processor.valid_rows,
        invalid_rows=processor.invalid_rows,
        duplicate_rows=processor.duplicate_rows,
        source_rows=processor.source_rows,
        warnings=warnings,
        diff=diff,
        true_rows=contributors,  # below k people, examples and distributions are withheld
        perturb=False,
    )
    report["per"] = "row"
    report["people"] = {"count": len(processor.people), "unnamed_rows": processor.unnamed_rows}
    report["kept_inside"] = list(hidden)
    return report


def protected_report(
    counts: RowCounts,
    perturber: Perturber,
    *,
    k: int,
    columns: list[str],
    warnings: list[str],
    examples: list[dict[str, Any]],
    diff: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """What an agent sees of a file of rows, in a preview or once sealed."""
    people, rows = counts.published(perturber, k)
    small = people is None
    return {
        "per": "row",
        "rows": {
            "count": rows,
            **({"fewer_than": k} if small else {}),
            "source_rows": None,
            "invalid": None,
            "duplicates": None,
            "invalid_reasons": {},
        },
        "people": {"count": people, **({"fewer_than": k} if small else {})},
        "columns": list(columns),
        "warnings": list(warnings),
        "suppressed": small,
        **({"suppressed_reason": f"fewer than {k} people: examples are withheld"} if small else {}),
        "perturbed": True,
        "based_on_sample": False,
        "distributions": {},
        "distributions_withheld": DISTRIBUTIONS_WITHHELD,
        "examples": [] if small else list(examples),
        **({"diff": diff} if diff is not None else {}),
    }


def agent_diff(
    diff: dict[str, Any] | None,
    perturber: Perturber,
    *,
    k: int,
    cell_key: int,
    parent_cell_key: int | None,
    small: bool,
) -> dict[str, Any] | None:
    """Who entered and who left since the parent, perturbed as a list's diff is: the same two
    sets of people, the same noise."""
    if diff is None:
        return None
    parent = parent_cell_key if parent_cell_key is not None else diff["parent_id"]
    shown: dict[str, Any] = {"parent_id": diff["parent_id"]}
    for name in ("added", "removed", "unchanged"):
        key = perturber.derive("diff", name, cell_key, str(parent))
        count = int(diff[name])
        visible = not small and perturber.shown(count, key, k)
        shown[name] = perturber.count(count, key) if visible else None
    return shown


def sealed_reports(
    processor: RowFileProcessor,
    perturber: Perturber,
    *,
    k: int,
    hidden: list[str],
    spec_warnings: list[str],
    diff: dict[str, Any] | None,
    parent_cell_key: int | None,
) -> tuple[dict[str, Any], list[str], int]:
    """The exact report with its agent view, the manifest's warnings, and the cell key of the
    file's contributors (what a child's diff is perturbed with)."""
    warnings = list(spec_warnings) + row_warnings(processor)
    report = exact_report(processor, warnings=warnings, diff=diff, hidden=hidden)
    counts = RowCounts.from_contributions(processor.contributions, perturber.salt)
    people, _rows = counts.published(perturber, k)
    report["agent_view"] = protected_report(
        counts,
        perturber,
        k=k,
        columns=processor.report.columns,
        warnings=spec_warnings,
        examples=list(report.get("examples") or []),
        diff=agent_diff(
            diff,
            perturber,
            k=k,
            cell_key=counts.cell_key,
            parent_cell_key=parent_cell_key,
            small=people is None,
        ),
    )
    return report, warnings, counts.cell_key
