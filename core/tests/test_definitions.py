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


# People the source's key (email) does not reach: fans without an address, and members whose
# view holds no contact details at all (ADR 0015).
PEOPLE = catalog_from_yaml(
    """
datasets:
  - name: fans
    grain: one row per fan
    purposes: [analysis, marketing]
    person_column: fan_number
    columns:
      - { name: fan_number, type: integer, nullable: false, group_by: true, measures: [sum] }
      - { name: email, pii: true }
      - { name: tier, allowed_values: [bronze, silver, gold] }
      - { name: spend, type: number }
    relations:
      - { to: visits, join_on: fan_number }
  - name: members
    grain: one row per member
    purposes: [analysis, marketing]
    person_column: member_id
    columns:
      - { name: member_id, type: integer, nullable: false }
      - { name: tier, allowed_values: [bronze, silver, gold] }
  - name: subscribers
    grain: one row per subscriber (email)
    purposes: [analysis, marketing]
    columns:
      - { name: email, pii: true }
      - { name: tier, allowed_values: [bronze, silver, gold] }
  - name: visits
    grain: one row per visit
    purposes: [analysis, marketing]
    columns:
      - { name: fan_number, type: integer }
      - { name: visited_at, type: timestamp }
"""
)


# Datasets with many rows per person: order lines whose e-mail address is often empty, lines
# the catalog lets count on their own, and scans that name no person at all (ADR 0015).
SHOP = catalog_from_yaml(
    """
datasets:
  - name: contacts
    grain: one row per contact (email)
    purposes: [analysis, marketing]
    columns:
      - { name: email, pii: true, nullable: false }
      - { name: region, allowed_values: [north, south] }
    relations:
      - { to: lines, join_on: email }
  - name: orders
    grain: one row per order
    purposes: [analysis, marketing]
    columns:
      - { name: order_id, type: integer, nullable: false }
      - { name: email, pii: true }
      - { name: amount, type: number }
  - name: lines
    grain: one row per order line
    purposes: [analysis, marketing]
    row_column: line_no
    columns:
      - { name: line_no, type: integer, nullable: false, group_by: true, measures: [sum] }
      - { name: email, pii: true }
      - { name: category, allowed_values: [tickets, merch] }
      - { name: amount, type: number }
  - name: scans
    grain: one row per scan at the door
    purposes: [analysis]
    row_column: scan_id
    columns:
      - { name: scan_id, type: integer, nullable: false }
      - { name: gate, allowed_values: [a, b] }
"""
)


def problems(error: pytest.ExceptionInfo[QueryRejected]) -> set[str]:
    return {p["code"] for p in error.value.details["problems"]}


def question_sql(
    question: dict[str, object], dialect: str = "postgres", catalog: Catalog = PEOPLE
) -> str:
    compiled = compile_question(
        catalog,
        parse_question(question),
        purpose="analysis",
        key_column="email",
        dialect=Dialect(dialect),
        salt="0123",
    )
    validated = validate_query(
        compiled.sql,
        catalog=catalog,
        views_schema="padhoc",
        purpose="analysis",
        key_column="email",
        key_type="email",
        asof=ASOF,
        dialect=dialect,
        aggregate=True,
    )
    assert "email" not in validated.output_columns
    return compiled.sql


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


@pytest.mark.parametrize("dialect", DIALECTS)
def test_a_question_counts_people_by_the_person_column(dialect: str) -> None:
    """One person is one value of the person column, so people without a key count. Their
    record key comes from the key when they have one, as a list preview's does."""
    text = "VARCHAR" if dialect == "trino" else "TEXT"
    sql = question_sql(
        {"dataset": "fans", "measures": ["people", "visits:count", "spend:sum"], "by": ["tier"]},
        dialect,
    )
    assert "fans.fan_number AS __key" in sql
    assert f"NULLIF(CAST(fans.fan_number AS {text}), '') IS NOT NULL" in sql
    assert (
        f"COALESCE(NULLIF(CAST(fans.email AS {text}), ''), "
        f"'person:' || NULLIF(CAST(fans.fan_number AS {text}), ''))" in sql
    )
    assert "MAX(__rk) AS __rk" in sql, "one record key per person, however many rows they have"

    by_key = question_sql({"dataset": "subscribers", "measures": ["people"]}, dialect)
    assert "subscribers.email AS __key" in by_key and "COALESCE" not in by_key
    assert f"NULLIF(CAST(subscribers.email AS {text}), '') IS NOT NULL" in by_key, (
        "people without a key, NULL or empty, are not counted as one person together"
    )


def test_a_dataset_without_the_key_answers_questions_but_makes_no_list() -> None:
    sql = question_sql({"dataset": "members", "measures": ["people"], "by": ["tier"]})
    assert "members.member_id AS __key" in sql
    assert "'person:' || NULLIF(CAST(members.member_id AS TEXT), '')" in sql
    assert "COALESCE" not in sql

    def compile_members_list() -> None:
        compile_list(
            PEOPLE,
            parse_list({"dataset": "members"}),
            purpose="marketing",
            key_column="email",
            dialect=Dialect("postgres"),
        )

    with pytest.raises(QueryRejected) as error:
        compile_members_list()
    assert problems(error) == {"not_a_person_dataset"}
    assert "root of a question" in error.value.details["problems"][0]["hint"]
    with pytest.raises(QueryRejected) as error:
        question_sql({"dataset": "visits", "measures": ["people"]})
    assert problems(error) == {"not_a_person_dataset"}

    with pytest.raises(QueryRejected) as error:
        question_sql({"measures": ["people"]})
    assert "fans, members, subscribers" in error.value.details["problems"][0]["hint"]
    with pytest.raises(QueryRejected) as error:
        compile_list(
            PEOPLE,
            parse_list({}),
            purpose="marketing",
            key_column="email",
            dialect=Dialect("postgres"),
        )
    assert error.value.details["problems"][0]["hint"].endswith(": fans, subscribers")


@pytest.mark.parametrize("dialect", DIALECTS)
def test_many_rows_per_person_add_up(dialect: str) -> None:
    """Without a related dataset a person's rows are all their own: their values are summed,
    not taken once, so a dataset of orders answers with whole totals."""
    sql = question_sql({"dataset": "orders", "measures": ["people", "amount:sum"]}, dialect, SHOP)
    assert "SUM(__v0) AS __v0" in sql and "COUNT(__v0) AS __n0" in sql
    assert "MAX(__v0)" not in sql and "COUNT(*) AS __rows" in sql
    assert "orders.email AS __key" in sql, "one person per key: rows without one are left out"
    with pytest.raises(QueryRejected) as error:
        question_sql({"dataset": "orders", "measures": ["orders:count"]}, dialect, SHOP)
    assert problems(error) == {"bad_measure"}, "rows are counted where the catalog names them"


@pytest.mark.parametrize("dialect", DIALECTS)
def test_a_row_that_names_nobody_counts_on_its_own(dialect: str) -> None:
    """With a row column a line without an e-mail address is one person of its own, so totals
    are complete. People with an address keep the record key a list preview gives them."""
    text = "VARCHAR" if dialect == "trino" else "TEXT"
    email = f"NULLIF(CAST(lines.email AS {text}), '')"
    line = f"CAST(lines.line_no AS {text})"
    question = {
        "dataset": "lines",
        "measures": ["people", "lines:count", "amount:sum"],
        "by": ["lines.category"],
    }
    compiled = compile_question(
        SHOP,
        parse_question(question),
        purpose="analysis",
        key_column="email",
        dialect=Dialect(dialect),
        salt="0123",
    )
    assert compiled.counted_by == ["email", "line_no"] and compiled.related is None
    assert [m.kind for m in compiled.measures] == ["people", "rows", "sum"]
    sql = question_sql(question, dialect, SHOP)
    assert f"COALESCE('p:' || {email}, 'r:' || {line}) AS __key" in sql
    assert f"WHERE ({email} IS NOT NULL OR lines.line_no IS NOT NULL)" in sql
    assert f"COALESCE({email}, 'row:' || {line})" in sql
    assert "SUM(__v0) AS __v0" in sql and "COUNT(*) AS __rows" in sql

    with pytest.raises(QueryRejected) as error:
        question_sql({"dataset": "lines", "measures": ["people", "contacts:count"]}, dialect, SHOP)
    assert problems(error) == {"many_rows_per_person"}, "a join would repeat each line"
    has = question_sql(
        {
            "dataset": "contacts",
            "measures": ["people", "lines:count", "lines.amount:sum"],
            "by": ["region"],
        },
        dialect,
        SHOP,
    )
    assert "LEFT JOIN lines AS r" in has, "from the person's side lines stay a related dataset"


def test_a_dataset_that_names_no_person_counts_rows() -> None:
    sql = question_sql(
        {"dataset": "scans", "measures": ["scans:count"], "by": ["gate"]}, "postgres", SHOP
    )
    assert "scans.scan_id AS __key" in sql and "WHERE scans.scan_id IS NOT NULL" in sql
    assert "'row:' || CAST(scans.scan_id AS TEXT)" in sql and "COALESCE" not in sql
    with pytest.raises(QueryRejected) as error:
        compile_list(
            SHOP,
            parse_list({"dataset": "scans"}),
            purpose="analysis",
            key_column="email",
            dialect=Dialect("postgres"),
        )
    assert problems(error) == {"not_a_person_dataset"}
    assert "root of a question" in error.value.details["problems"][0]["hint"]

    described = {d["name"]: d for d in SHOP.describe(key_column="email")["datasets"]}
    assert {name: d.get("counts_rows_by") for name, d in described.items()} == {
        "contacts": None,
        "orders": None,
        "lines": "line_no",
        "scans": "scan_id",
    }
    assert described["scans"]["counts_people_by"] is None
    assert described["lines"]["counts_people_by"] == "email"
    assert "counts_rows_by" not in described["contacts"]
    lines = SHOP.dataset("lines")
    assert lines is not None
    number = lines.column("line_no")
    assert number is not None
    roles = lines.roles(number, "email")
    assert (roles.identifier, roles.group_by, roles.measures) == (True, False, ())
    with pytest.raises(QueryRejected) as error:
        question_sql(
            {"dataset": "lines", "measures": ["people"], "by": ["line_no"]}, "postgres", SHOP
        )
    assert problems(error) == {"not_groupable"}, "a cell per row would show one line"


def test_a_list_holds_only_people_with_a_key() -> None:
    compiled = compile_list(
        PEOPLE,
        parse_list({"dataset": "fans", "where": [{"field": "tier", "eq": "gold"}]}),
        purpose="marketing",
        key_column="email",
        dialect=Dialect("postgres"),
    )
    assert compiled.sql == (
        "SELECT fans.email FROM fans WHERE fans.email IS NOT NULL AND fans.tier = 'gold'"
    )


def test_the_person_column_is_an_identifier() -> None:
    """Grouping by it would put one person in a cell, whatever the catalog says."""
    fans = PEOPLE.dataset("fans")
    assert fans is not None
    number = fans.column("fan_number")
    assert number is not None
    assert number.roles("email").group_by, "elsewhere the catalog's explicit roles apply"
    roles = fans.roles(number, "email")
    assert (roles.identifier, roles.filter, roles.group_by, roles.measures) == (
        True,
        False,
        False,
        (),
    )
    for question, code in (
        ({"dataset": "fans", "measures": ["people"], "by": ["fan_number"]}, "not_groupable"),
        ({"dataset": "fans", "measures": ["fan_number:sum"]}, "not_a_measure"),
    ):
        with pytest.raises(QueryRejected) as error:
            question_sql(question)
        assert problems(error) == {code}
    described = {d["name"]: d for d in PEOPLE.describe(key_column="email")["datasets"]}
    assert {name: d["counts_people_by"] for name, d in described.items()} == {
        "fans": "fan_number",
        "members": "member_id",
        "subscribers": "email",
        "visits": None,
    }
    assert described["fans"]["columns"][0]["roles"] == {
        "filter": False,
        "group_by": False,
        "measures": [],
    }
    one = PEOPLE.describe_dataset("members", key_column="email")
    assert one is not None and one["counts_people_by"] == "member_id"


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
