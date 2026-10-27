from __future__ import annotations

from datetime import datetime

import pytest

from sealpod_core.catalog.schema import Catalog
from sealpod_core.errors import QueryRejected
from sealpod_core.sqlcheck import validate_query


def check(catalog: Catalog, asof: datetime, sql: str, purpose: str = "marketing"):
    return validate_query(
        sql, catalog=catalog, views_schema="sealpod", purpose=purpose, key_column="email", asof=asof
    )


def codes(catalog: Catalog, asof: datetime, sql: str, purpose: str = "marketing") -> list[str]:
    with pytest.raises(QueryRejected) as excinfo:
        check(catalog, asof, sql, purpose)
    return [p["code"] for p in excinfo.value.details["problems"]]


def test_segment_expansion_and_qualification(catalog: Catalog, asof: datetime) -> None:
    result = check(
        catalog,
        asof,
        "SELECT email, first_name FROM marketing_contacts WHERE {{segment:active_fan}} AND country = 'NL'",
    )
    assert result.resolved.startswith(
        "SELECT email, first_name FROM sealpod.marketing_contacts WHERE (last_event_at >= CAST('2026-10-27T12:00:00+00:00' AS TIMESTAMPTZ)"
    )
    assert result.datasets == ["marketing_contacts"]
    assert result.output_columns == ["email", "first_name"]
    assert result.segments_used == ["active_fan"]
    assert (
        result.sha256
        == validate_query(
            result.original,
            catalog=catalog,
            views_schema="sealpod",
            purpose="marketing",
            key_column="email",
            asof=asof,
        ).sha256
    )


def test_star_expands_to_exportable_columns(catalog: Catalog, asof: datetime) -> None:
    result = check(catalog, asof, "SELECT * FROM marketing_contacts m WHERE now() > last_event_at")
    assert "internal_score" not in result.output_columns
    assert result.output_columns == ["email", "first_name", "country", "fan_id", "last_event_at"]
    assert "CAST('2026-10-27T12:00:00+00:00' AS TIMESTAMPTZ) > last_event_at" in result.resolved


def test_joins_and_aggregates(catalog: Catalog, asof: datetime) -> None:
    result = check(
        catalog,
        asof,
        "SELECT m.email, sum(o.amount) AS total FROM marketing_contacts m JOIN fan_orders o ON o.fan_id = m.fan_id GROUP BY m.email",
    )
    assert result.datasets == ["fan_orders", "marketing_contacts"]
    assert result.output_columns == ["email", "total"]


def test_ctes_and_subqueries(catalog: Catalog, asof: datetime) -> None:
    result = check(
        catalog,
        asof,
        "WITH big AS (SELECT fan_id, sum(amount) AS total FROM fan_orders GROUP BY fan_id) SELECT m.email, b.total FROM marketing_contacts m JOIN big b ON b.fan_id = m.fan_id",
    )
    assert result.output_columns == ["email", "total"]
    result = check(catalog, asof, "SELECT s.email FROM (SELECT email FROM marketing_contacts) s")
    assert result.output_columns == ["email"]
    result = check(
        catalog,
        asof,
        "SELECT email FROM marketing_contacts WHERE fan_id IN (SELECT fan_id FROM fan_orders WHERE amount > 10)",
    )
    assert "sealpod.fan_orders" in result.resolved


def test_current_date_and_limit_warning(catalog: Catalog, asof: datetime) -> None:
    result = check(
        catalog,
        asof,
        "SELECT email FROM marketing_contacts WHERE last_event_at > CURRENT_DATE - 7 LIMIT 10",
    )
    assert "CAST('2026-10-27T12:00:00+00:00' AS DATE)" in result.resolved
    assert any("LIMIT without ORDER BY" in w for w in result.warnings)


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("SELECT email, internal_score FROM marketing_contacts", ["column_not_exportable"]),
        (
            "SELECT email, CASE WHEN internal_score > 5 THEN 'a' END AS tier FROM marketing_contacts",
            ["column_not_exportable"],
        ),
        (
            "SELECT email FROM (SELECT email, internal_score FROM marketing_contacts) s",
            ["column_not_exportable"],
        ),
        ("SELECT email FROM marketing_contacts ORDER BY random() LIMIT 5", ["non_deterministic"]),
        ("SELECT first_name FROM marketing_contacts", ["key_column_missing"]),
        ("SELECT email FROM finance_only", ["purpose_not_allowed"]),
        (
            "SELECT email FROM marketing_contacts WHERE fan_id IN (SELECT fan_id FROM finance_only)",
            ["purpose_not_allowed"],
        ),
        ("SELECT email INTO x FROM marketing_contacts", ["forbidden_clause", "unknown_dataset"]),
        ("SELECT email FROM marketing_contacts FOR UPDATE", ["forbidden_clause"]),
        ("SELECT email FROM marketing_contacts; DELETE FROM x", ["single_statement"]),
        ("SELECT email FROM public.marketing_contacts", ["unknown_dataset"]),
        ("SELECT email FROM nowhere", ["unknown_dataset", "unknown_column"]),
        ("SELECT email, country AS email FROM marketing_contacts", ["duplicate_output"]),
        ("SELECT email FROM marketing_contacts WHERE {{segment:nope}}", ["unknown_segment"]),
        ("SELECT email FROM marketing_contacts WHERE created > :since", ["unknown_parameter"]),
        ("SELECT email, pg_sleep(10) FROM marketing_contacts", ["forbidden_function"]),
        (
            "SELECT email FROM marketing_contacts UNION SELECT email FROM fan_orders",
            ["set_operation"],
        ),
        ("SELECT email FROM generate_series(1, 10)", ["table_function", "unknown_column"]),
        ("DELETE FROM marketing_contacts", ["not_a_select"]),
        (
            "SELECT * FROM marketing_contacts m JOIN fan_orders o ON o.fan_id = m.fan_id",
            ["star_not_allowed", "key_column_missing"],
        ),
        ("", ["empty"]),
        ("SELECT email FROM marketing_contacts WHERE (", ["parse_error"]),
    ],
)
def test_rejections(catalog: Catalog, asof: datetime, sql: str, expected: list[str]) -> None:
    assert codes(catalog, asof, sql) == expected


def test_rejection_carries_hints(catalog: Catalog, asof: datetime) -> None:
    with pytest.raises(QueryRejected) as excinfo:
        check(catalog, asof, "SELECT first_name FROM marketing_contacts")
    problem = excinfo.value.details["problems"][0]
    assert problem["hint"] == "add email to the SELECT list"
    assert excinfo.value.status == 422 and excinfo.value.code == "query_rejected"
