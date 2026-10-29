"""The Open Audience Protocol template's catalog: valid, and every example query passes the
validator in both dialects it is meant for (PostgreSQL and Trino)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from padhoc_core.catalog.schema import catalog_from_yaml
from padhoc_core.sqlcheck import validate_query

CATALOG = catalog_from_yaml(
    (Path(__file__).resolve().parents[2] / "examples" / "oap" / "catalog.yaml").read_text("utf-8")
)


@pytest.mark.parametrize("dialect", ["postgres", "trino"])
@pytest.mark.parametrize("example", CATALOG.example_queries, ids=lambda e: e.name)
def test_example_queries_validate(example, dialect: str) -> None:
    validated = validate_query(
        example.query,
        catalog=CATALOG,
        views_schema="padhoc",
        purpose=example.purpose,
        key_column="email",
        key_type="email",
        asof=datetime(2026, 10, 30, 9, 0, tzinfo=UTC),
        dialect=dialect,
    )
    assert "email" in validated.sensitive_columns


def test_advertising_needs_the_ads_consent_dataset() -> None:
    assert CATALOG.dataset("fan_email_contacts").purposes == ["marketing", "analysis"]  # type: ignore[union-attr]
    assert [d.name for d in CATALOG.datasets_for_purpose("advertising")] == [
        "fan_ads_contacts",
        "fan_event_attendance",
    ]
