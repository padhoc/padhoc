"""Files of rows (ADR 0016) before they are sealed: counted per person when a snapshot is asked
for, and previewed with the numbers an agent may see.

The preview publishes the number of people and the number of rows as ``rowfiles`` protects
them, masked examples of the columns that leave, and no distributions.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from padhoc_core.config import Settings
from padhoc_core.db.models import Source
from padhoc_core.definitions import Dialect, RowFile, row_file
from padhoc_core.disclosure import Perturber
from padhoc_core.errors import RowLimitExceeded
from padhoc_core.rowfiles import RowCounts, count_sql, counts_from_row, file_processor
from padhoc_core.rowfiles import protected_report as protected
from padhoc_core.rows import sha256_digest
from padhoc_core.services.common import WorkspacePolicy
from padhoc_core.sqlcheck import DIALECTS

if TYPE_CHECKING:
    from padhoc_core.services.queries import PreparedQuery


def count(adapter: Any, resolved: str, source: Source, rows: RowFile, salt: str) -> RowCounts:
    """The exact numbers behind a file of rows, in one statement. Never published as they are."""
    sql = count_sql(
        resolved,
        key_column=source.key_column,
        row_column=rows.row_column,
        dialect=Dialect(DIALECTS.get(source.type, "postgres")),
        salt=salt,
    )
    _columns, found = adapter.sample(sql, 1)
    return counts_from_row(found[0] if found else None)


def check_size(counts: RowCounts, perturber: Perturber, source: Source) -> int:
    """Refuse a file above the source's row limit, decided on the perturbed number of rows as a
    list decides on its perturbed count. Returns that number."""
    rows = round(perturber.total(counts.rows, counts.largest, counts.cell_key, "rows"))
    if rows > source.max_rows:
        raise RowLimitExceeded(
            f"the file holds about {rows:,} rows; the source allows at most {source.max_rows:,}",
            details={"rows": rows, "max_rows": source.max_rows},
        )
    return rows


async def preview(
    settings: Settings,
    policy: WorkspacePolicy,
    perturber: Perturber,
    adapter: Any,
    *,
    source: Source,
    purpose: str,
    prepared: PreparedQuery,
) -> dict[str, Any]:
    from padhoc_core.services.queries import query_view

    rows = prepared.rows
    assert rows is not None
    resolved = prepared.validated.resolved
    counts = await asyncio.to_thread(count, adapter, resolved, source, rows, perturber.salt)
    check_size(counts, perturber, source)
    columns, sample = await asyncio.to_thread(
        adapter.sample, resolved, settings.preview_sample_rows
    )
    names = [column.name for column in columns]
    processor = file_processor(
        rows,
        names,
        catalog=prepared.catalog,
        key_column=source.key_column,
        key_type=source.key_type,
        default_country=source.default_country,
        digest=sha256_digest,
        sensitive=prepared.validated.sensitive_columns,
        k=policy.k_anonymity,
    )
    for row in sample:
        processor.process(row)
    report = protected(
        counts,
        perturber,
        k=policy.k_anonymity,
        columns=processor.report.columns,
        warnings=list(prepared.validated.warnings),
        examples=processor.report.examples,
    )
    people = report["people"]["count"]
    return {
        "ok": True,
        "source": {"id": str(source.id), "slug": source.slug},
        "purpose": purpose,
        "catalog_version": prepared.catalog_version.version,
        "query": query_view(prepared, columns),
        "estimated_rows": report["rows"]["count"],
        "estimated_people": people,
        **({"estimated_people_fewer_than": policy.k_anonymity} if people is None else {}),
        "max_rows": source.max_rows,
        "report": report,
    }


def schema(columns: list[str], sensitive: list[str], rows: RowFile | None) -> dict[str, Any]:
    """A snapshot's stored schema: its output columns, and for a file of rows also what it is
    made of and which columns stay inside, which every later step reads to decide what may
    leave."""
    hidden = set(rows.hidden) if rows else set()
    stored: dict[str, Any] = {
        "columns": [
            {
                "name": name,
                "sensitive": name in sensitive,
                **({"kept_inside": True} if name in hidden else {}),
            }
            for name in columns
        ]
    }
    if rows is not None:
        stored["rows"] = rows.as_dict()
    return stored


def view(stored: dict[str, Any] | None) -> dict[str, Any]:
    """What one row of a snapshot is, and for a file of rows which columns stay inside."""
    rows = row_file(stored)
    if rows is None:
        return {"per": "person"}
    return {
        "per": "row",
        "rows_of": {"dataset": rows.dataset, "row_column": rows.row_column, "people": rows.people},
        "kept_inside": list(rows.hidden),
    }
