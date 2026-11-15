"""Structured definitions (ADR 0013) without a database: the compiler, column roles, the plain
language, and the SQL it writes passing the same validator as agent SQL in both dialects."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from padhoc_core.catalog.schema import Catalog, Column, catalog_from_yaml
from padhoc_core.definitions import (
    Dialect,
    compile_list,
    compile_question,
    describe_list,
    describe_question,
    parse_list,
    parse_question,
    wrap_holdout,
)
from padhoc_core.errors import QueryRejected
from padhoc_core.sqlcheck import validate_query

ROOT = Path(__file__).resolve().parents[2]
DEMO = catalog_from_yaml((ROOT / "examples" / "fanalists-demo" / "catalog.yaml").read_text())
ASOF = datetime(2026, 11, 15, 12, 0, tzinfo=UTC)
DIALECTS = ["postgres", "trino"]

LIST = {
    "where": [
        {"segment": "active_fan"},
        {"field": "country", "in": ["NL", "BE"]},
        {"has": "fan_orders", "where": [{"field": "category", "eq": "ticket"}], "within": "180d"},
        {"has_no": "fan_orders", "where": [{"field": "category", "eq": "merchandise"}]},
        {"any": [{"field": "tier", "eq": "gold"}, {"not": {"field": "events_attended", "lt": 3}}]},
        {"field": "internal_score", "gte": 50},
    ],
    "columns": ["first_name", "tier", {"name": "spent", "sum": "fan_orders.amount"}],
    "order_by": [{"field": "spent", "desc": True}],
    "limit": 500,
}
QUESTION = {
    "measures": ["people", "fan_orders:count", "fan_orders.amount:sum", "fan_orders.amount:avg"],
    "by": ["tier", "fan_orders.ordered_at:month", "segment:active_fan"],
    "where": [{"field": "country", "ne": "GB"}, {"field": "fan_orders.category", "eq": "ticket"}],
}


def problems(error: pytest.ExceptionInfo[QueryRejected]) -> set[str]:
    return {p["code"] for p in error.value.details["problems"]}


@pytest.mark.parametrize("dialect", DIALECTS)
def test_a_list_compiles_to_sql_the_validator_accepts(dialect: str) -> None:
    compiled = compile_list(
        DEMO, parse_list(LIST), purpose="marketing", key_column="email", dialect=Dialect(dialect)
    )
    validated = validate_query(
        compiled.sql,
        catalog=DEMO,
        views_schema="padhoc",
        purpose="marketing",
        key_column="email",
        key_type="email",
        asof=ASOF,
        dialect=dialect,
    )
    assert validated.output_columns == ["email", "first_name", "tier", "spent"]
    assert validated.segments_used == ["active_fan"]
    assert "ORDER BY spent DESC, marketing_contacts.email LIMIT 500" in compiled.sql
    assert validated.sensitive_columns == ["email", "first_name"]


@pytest.mark.parametrize("dialect", DIALECTS)
def test_a_question_compiles_to_aggregate_sql(dialect: str) -> None:
    compiled = compile_question(
        DEMO,
        parse_question(QUESTION),
        purpose="analysis",
        key_column="email",
        dialect=Dialect(dialect),
        salt="0123",
    )
    assert compiled.related == "fan_orders"
    assert [d.name for d in compiled.dimensions] == [
        "tier",
        "fan_orders_ordered_at_month",
        "segment_active_fan",
    ]
    assert [m.kind for m in compiled.measures] == ["people", "rows", "sum", "avg"]
    assert compiled.values == ["fan_orders.amount"], "sum and avg share one value column"
    assert "LEAST(GREATEST(__v0, -2000), 2000)" in compiled.sql, "the catalog's cap clips"
    validated = validate_query(
        compiled.sql,
        catalog=DEMO,
        views_schema="padhoc",
        purpose="analysis",
        key_column="email",
        key_type="email",
        asof=ASOF,
        dialect=dialect,
        aggregate=True,
    )
    assert "__people" in validated.output_columns and "email" not in validated.output_columns
    with pytest.raises(QueryRejected) as error:
        validate_query(
            compiled.sql,
            catalog=DEMO,
            views_schema="padhoc",
            purpose="analysis",
            key_column="email",
            key_type="email",
            asof=ASOF,
            dialect=dialect,
        )
    assert "key_column_missing" in problems(error), "list mode still wants the key"
    assert " JOIN fan_orders AS r" in compiled.sql and "LEFT JOIN" not in compiled.sql, (
        "related dimensions and row conditions need a related row"
    )


@pytest.mark.parametrize("dialect", DIALECTS)
def test_root_values_count_once_per_person(dialect: str) -> None:
    """A person's own value repeats on each related row; it is taken once. A related dataset
    that only feeds measures keeps people without related rows."""
    compiled = compile_question(
        DEMO,
        parse_question(
            {"measures": ["people", "events_attended:sum", "fan_orders:count"], "by": ["tier"]}
        ),
        purpose="analysis",
        key_column="email",
        dialect=Dialect(dialect),
        salt="0123",
    )
    assert compiled.values == ["marketing_contacts.events_attended"]
    assert "MAX(__v0) AS __v0" in compiled.sql and "SUM(__v0) AS __v0" not in compiled.sql
    assert "MAX(CASE WHEN __v0 IS NULL THEN 0 ELSE 1 END) AS __n0" in compiled.sql
    assert "LEFT JOIN fan_orders AS r" in compiled.sql and "COUNT(__rel) AS __rows" in compiled.sql
    validate_query(
        compiled.sql,
        catalog=DEMO,
        views_schema="padhoc",
        purpose="analysis",
        key_column="email",
        key_type="email",
        asof=ASOF,
        dialect=dialect,
        aggregate=True,
    )
    related = compile_question(
        DEMO,
        parse_question({"measures": ["fan_orders.amount:sum"], "by": ["tier"]}),
        purpose="analysis",
        key_column="email",
        dialect=Dialect(dialect),
        salt="0123",
    )
    assert "SUM(__v0) AS __v0" in related.sql and "COUNT(__v0) AS __n0" in related.sql


def test_proposed_segments_may_not_test_pii_with_values() -> None:
    from padhoc_core.errors import ValidationFailed
    from padhoc_core.services.segment_proposals import check_condition

    def check(condition: str) -> None:
        check_condition(
            DEMO,
            condition,
            ["marketing_contacts"],
            "postgres",
            key_column="email",
            key_type="email",
        )

    check("events_attended >= 10 AND email IS NOT NULL")
    check("fan_id IN (SELECT fan_id FROM fan_orders WHERE amount > 100)")
    for smuggled in (
        "email = 'fan7@example.org'",
        "lower(email) LIKE 'fan7%'",
        "first_name = 'Ada' OR tier = 'gold'",
    ):
        with pytest.raises(ValidationFailed) as error:
            check(smuggled)
        assert error.value.code == "sensitive_filter" and "sensitive" in error.value.message


def test_column_roles_follow_the_catalog() -> None:
    contacts = DEMO.dataset("marketing_contacts")
    assert contacts is not None
    roles = {c.name: c.roles("email") for c in contacts.columns}
    assert (roles["email"].filter, roles["email"].filter_values) == (True, False)
    assert roles["first_name"].group_by is False and roles["first_name"].filter_values is False
    assert roles["fan_id"].filter is False and roles["fan_id"].group_by is False
    assert roles["tier"].group_by and roles["city"].group_by
    assert roles["internal_score"].filter_values and roles["internal_score"].measures == ()
    assert roles["internal_score"].group_by is False
    assert roles["events_attended"].measures == ("sum", "avg")
    explicit = Column(name="score", type="number", exportable=False, measures=["avg"])
    assert explicit.roles("email").measures == ("avg",)
    assert Column(name="amount", type="number").roles("email").group_by is False
    assert Column(name="amount", type="number", buckets=[10, 50]).roles("email").group_by


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        ({"where": [{"field": "email", "eq": "a@b.co"}]}, {"sensitive_filter"}),
        ({"where": [{"field": "first_name", "in": ["Sanne"]}]}, {"sensitive_filter"}),
        ({"where": [{"field": "fan_id", "eq": 7}]}, {"not_filterable"}),
        ({"where": [{"field": "country", "eq": "FR"}]}, {"bad_value"}),
        ({"where": [{"field": "events_attended", "eq": "many"}]}, {"bad_value"}),
        ({"where": [{"field": "tier", "within": "30d"}]}, {"not_temporal"}),
        ({"where": [{"field": "fan_orders.amount", "gt": 5}]}, {"other_dataset"}),
        ({"where": [{"segment": "nope"}]}, {"unknown_segment"}),
        ({"where": [{"has": "service_contacts"}]}, {"purpose_not_allowed"}),
        ({"columns": ["internal_score"]}, {"column_not_exportable"}),
        ({"columns": [{"name": "tier", "count": "fan_orders"}]}, {"duplicate_output"}),
        ({"order_by": [{"field": "first_name"}]}, {"not_orderable"}),
        ({"dataset": "fan_orders"}, {"not_a_person_dataset"}),
    ],
)
def test_lists_are_checked_against_the_roles(
    definition: dict[str, object], expected: set[str]
) -> None:
    with pytest.raises(QueryRejected) as error:
        compile_list(
            DEMO,
            parse_list(definition),
            purpose="marketing",
            key_column="email",
            dialect=Dialect("postgres"),
        )
    assert problems(error) == expected


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ({"measures": ["people"], "by": ["first_name"]}, {"not_groupable"}),
        ({"measures": ["people"], "by": ["created_at"]}, {"grain_required"}),
        ({"measures": ["people"], "by": ["tier:month"]}, {"bad_grain"}),
        ({"measures": ["internal_score:sum"]}, {"not_a_measure"}),
        ({"measures": ["amount:max"]}, {"bad_measure"}),
        ({"measures": ["marketing_contacts:count"]}, {"bad_measure"}),
    ],
)
def test_questions_are_checked_against_the_roles(
    question: dict[str, object], expected: set[str]
) -> None:
    with pytest.raises(QueryRejected) as error:
        compile_question(
            DEMO,
            parse_question(question),
            purpose="analysis",
            key_column="email",
            dialect=Dialect("postgres"),
            salt="s",
        )
    assert problems(error) == expected


def test_one_related_dataset_per_question() -> None:
    catalog = Catalog.model_validate(
        {
            "datasets": [
                {
                    "name": "people",
                    "purposes": ["analysis"],
                    "columns": [{"name": "email"}, {"name": "person_id", "type": "integer"}],
                    "relations": [
                        {"to": "orders", "join_on": "person_id"},
                        {"to": "visits", "join_on": "person_id"},
                    ],
                },
                {
                    "name": "orders",
                    "purposes": ["analysis"],
                    "columns": [{"name": "person_id"}, {"name": "amount", "type": "number"}],
                },
                {
                    "name": "visits",
                    "purposes": ["analysis"],
                    "columns": [{"name": "person_id"}, {"name": "minutes", "type": "integer"}],
                },
            ]
        }
    )
    with pytest.raises(QueryRejected) as error:
        compile_question(
            catalog,
            parse_question({"measures": ["orders.amount:sum", "visits.minutes:sum"]}),
            purpose="analysis",
            key_column="email",
            dialect=Dialect("postgres"),
            salt="s",
        )
    assert problems(error) == {"too_many_datasets"}


def test_malformed_definitions_get_readable_errors() -> None:
    with pytest.raises(QueryRejected) as error:
        parse_list({"where": [{"field": "tier", "eq": "gold", "ne": "bronze"}]})
    assert "exactly one of" in str(error.value)
    with pytest.raises(QueryRejected) as error:
        parse_list({"where": [{"columns": 1}]})
    assert "a condition has one of" in str(error.value)
    with pytest.raises(QueryRejected):
        parse_question({"measures": []})
    with pytest.raises(QueryRejected):
        parse_list({"holdout": 0.9})


def test_definitions_read_as_sentences() -> None:
    text = describe_list(DEMO, parse_list({**LIST, "holdout": 0.1}), dataset="marketing_contacts")
    assert text.startswith("marketing_contacts where in segment Active fan, country is NL or BE")
    assert "who have fan_orders (category is ticket) in the last 180 days" in text
    assert "who have no fan_orders (category is merchandise)" in text
    assert "(tier is gold or not (events_attended is below 3))" in text
    assert text.endswith("At most 500 people. 10% held out.")
    question = describe_question(DEMO, parse_question(QUESTION), dataset="marketing_contacts")
    assert question.startswith(
        "People, number of fan_orders, sum of fan_orders.amount and average of fan_orders.amount"
        " by tier, month of fan_orders.ordered_at and whether in segment Active fan"
    )


def test_a_holdout_wraps_the_validated_sql() -> None:
    wrapped = wrap_holdout(
        "SELECT email FROM padhoc.marketing_contacts",
        key_column="email",
        fraction=0.1,
        seed="spring",
        dialect=Dialect("postgres"),
    )
    assert wrapped.startswith("SELECT * FROM (SELECT email FROM padhoc.marketing_contacts)")
    assert "'holdout:spring:'" in wrapped and wrapped.endswith("% 10000 >= 1000")


@pytest.mark.parametrize(
    ("dialect", "instant"),
    [
        ("postgres", "CAST('2026-10-01 10:30:00+00:00' AS TIMESTAMPTZ)"),
        ("trino", "CAST('2026-10-01 10:30:00 UTC' AS TIMESTAMP WITH TIME ZONE)"),
    ],
)
def test_a_timestamp_with_an_offset_keeps_it(dialect: str, instant: str) -> None:
    """``12:30+02:00`` is 10:30 UTC, not 12:30 in whatever zone the session uses."""
    definition = {
        "where": [{"field": "last_event_at", "gte": "2026-10-01T12:30:00+02:00"}],
        "columns": ["tier"],
    }
    compiled = compile_list(
        DEMO,
        parse_list(definition),
        purpose="marketing",
        key_column="email",
        dialect=Dialect(dialect),
    )
    assert f"marketing_contacts.last_event_at >= {instant}" in compiled.sql
    validate_query(
        compiled.sql,
        catalog=DEMO,
        views_schema="padhoc",
        purpose="marketing",
        key_column="email",
        key_type="email",
        asof=ASOF,
        dialect=dialect,
    )
    naive = Dialect(dialect).timestamp(datetime(2026, 10, 1, 12, 30))
    assert naive == "CAST('2026-10-01 12:30:00' AS TIMESTAMP)", "a wall-clock time stays one"
