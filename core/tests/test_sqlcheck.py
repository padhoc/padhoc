from __future__ import annotations

from datetime import datetime

import pytest

from padhoc_core.catalog.schema import Catalog
from padhoc_core.errors import QueryRejected
from padhoc_core.sqlcheck import validate_query


def check(catalog: Catalog, asof: datetime, sql: str, purpose: str = "marketing"):
    return validate_query(
        sql, catalog=catalog, views_schema="padhoc", purpose=purpose, key_column="email", asof=asof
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
        "SELECT email, first_name FROM padhoc.marketing_contacts WHERE (last_event_at >= CAST('2026-10-27T12:00:00+00:00' AS TIMESTAMPTZ)"
    )
    assert result.datasets == ["marketing_contacts"]
    assert result.output_columns == ["email", "first_name"]
    assert result.segments_used == ["active_fan"]
    assert (
        result.sha256
        == validate_query(
            result.original,
            catalog=catalog,
            views_schema="padhoc",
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
    assert "padhoc.fan_orders" in result.resolved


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
        (
            "SELECT m.email, (SELECT a.internal_score FROM marketing_contacts a "
            "WHERE a.fan_id = m.fan_id UNION ALL SELECT b.internal_score FROM marketing_contacts b "
            "WHERE b.fan_id = m.fan_id AND 1 = 0) AS score FROM marketing_contacts m",
            ["set_operation"],
        ),
        (
            "WITH u AS (SELECT email FROM marketing_contacts "
            "EXCEPT SELECT email FROM marketing_contacts WHERE country = 'NL') SELECT email FROM u",
            ["set_operation", "unknown_column"],
        ),
        (
            "SELECT email FROM marketing_contacts WHERE fan_id IN "
            "(SELECT fan_id FROM fan_orders INTERSECT SELECT fan_id FROM fan_orders)",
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


# --- sensitive columns: a count must not answer a question about one person -----------------


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT email FROM marketing_contacts WHERE email = 'someone@example.org'",
        "SELECT email FROM marketing_contacts WHERE email = 'someone@example.org' AND internal_score > 0.7",
        "SELECT email FROM marketing_contacts WHERE email LIKE 'a%'",
        "SELECT email FROM marketing_contacts WHERE email IN ('a@example.org', 'b@example.org')",
        "SELECT email FROM marketing_contacts WHERE email BETWEEN 'a' AND 'b'",
        "SELECT email FROM marketing_contacts WHERE lower(email) = lower('A@example.org')",
        "SELECT email FROM marketing_contacts WHERE starts_with(email, 'a')",
        "SELECT email FROM marketing_contacts WHERE length(first_name) = 3",
        "SELECT email FROM marketing_contacts WHERE email = ANY(ARRAY['a@example.org'])",
        "SELECT email, CASE WHEN email = 'a@example.org' THEN country END AS c FROM marketing_contacts",
        "SELECT email FROM marketing_contacts ORDER BY email = 'a@example.org' DESC LIMIT 1",
        "WITH x AS (SELECT email AS e FROM marketing_contacts) SELECT e AS email FROM x WHERE e = 'a@example.org'",
        "WITH x AS (SELECT left(email, 3) AS p, email FROM marketing_contacts) SELECT email FROM x WHERE p = 'abc'",
        "SELECT m.email FROM marketing_contacts m WHERE m.email IN (SELECT 'a@example.org' FROM fan_orders)",
        "SELECT m.email FROM marketing_contacts m WHERE EXISTS (SELECT 1 FROM marketing_contacts n WHERE n.email = 'a@example.org')",
        "SELECT email FROM marketing_contacts GROUP BY email HAVING max(email) > 'm'",
        "SELECT email FROM marketing_contacts WHERE NULLIF(email, 'a@example.org') IS NULL",
        "SELECT email FROM marketing_contacts WHERE lower(nullif(email, 'a@example.org')) IS NULL",
        "SELECT email FROM marketing_contacts ORDER BY NULLIF(email, 'a@example.org') NULLS FIRST",
        "SELECT email FROM marketing_contacts WHERE greatest(first_name, 'M') = first_name",
        "SELECT email FROM marketing_contacts WHERE substring(email FROM '^a@example') IS NOT NULL",
        "SELECT email, least(first_name, 'M') AS l FROM marketing_contacts",
    ],
)
def test_sensitive_columns_are_not_compared_with_values(
    catalog: Catalog, asof: datetime, sql: str
) -> None:
    assert "sensitive_filter" in codes(catalog, asof, sql)


@pytest.mark.parametrize(
    "sql",
    [
        "WITH x AS (SELECT 'a@example.org' AS email FROM fan_orders) SELECT m.email FROM marketing_contacts m JOIN x ON m.email = x.email",
        "SELECT 'a@example.org' AS email FROM marketing_contacts",
        "SELECT country AS email FROM marketing_contacts",
    ],
)
def test_sensitive_columns_come_from_the_data(catalog: Catalog, asof: datetime, sql: str) -> None:
    assert "sensitive_origin" in codes(catalog, asof, sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT substring(email, 2) AS email FROM marketing_contacts",
        "SELECT email, right(first_name, 3) AS first_name FROM marketing_contacts",
        "SELECT email, trim(leading 'A' from first_name) AS first_name FROM marketing_contacts",
        "SELECT email, min(first_name) AS first_name FROM marketing_contacts GROUP BY email",
        "WITH a AS (SELECT email, substring(first_name, 2) AS x FROM marketing_contacts) "
        "SELECT email, x AS first_name FROM a",
        "WITH a AS (SELECT reverse(email) AS email FROM marketing_contacts) SELECT email FROM a",
        "SELECT s.email FROM (SELECT lower(substring(email, 4)) AS email "
        "FROM marketing_contacts) s",
    ],
)
def test_a_column_named_like_a_sensitive_one_is_that_column(
    catalog: Catalog, asof: datetime, sql: str
) -> None:
    """Reports show the first character of the key and of PII columns: a value moved under
    that name would show a different character each time."""
    assert "sensitive_transform" in codes(catalog, asof, sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT email, lower(trim(first_name)) AS first_name FROM marketing_contacts",
        "SELECT email, CAST(first_name AS TEXT) AS first_name FROM marketing_contacts",
        "WITH a AS (SELECT email, first_name AS f FROM marketing_contacts) "
        "SELECT email, f AS first_name FROM a",
        "SELECT email, substring(email, 2, 1) AS c02, left(first_name, 1) AS f FROM marketing_contacts",
    ],
)
def test_a_sensitive_column_may_change_case_or_name(
    catalog: Catalog, asof: datetime, sql: str
) -> None:
    check(catalog, asof, sql)


@pytest.mark.parametrize(
    "sql",
    [
        # The key renamed by position, then compared with an address: a presence test.
        "WITH c(x) AS (SELECT email FROM marketing_contacts) SELECT email FROM marketing_contacts "
        "WHERE EXISTS (SELECT 1 FROM c WHERE c.x = 'a@example.org')",
        "SELECT email FROM marketing_contacts WHERE EXISTS "
        "(SELECT 1 FROM (SELECT email FROM marketing_contacts) t(x) WHERE t.x = 'a@example.org')",
        # A first name, or a non-exportable score, out under the name of an exportable column.
        "WITH c(email, country) AS (SELECT email, first_name FROM marketing_contacts) "
        "SELECT email, country FROM c",
        "WITH c(email, country) AS (SELECT email, internal_score FROM marketing_contacts) "
        "SELECT email, country FROM c",
        "SELECT m.email, m.country FROM marketing_contacts AS m(email, country)",
    ],
)
def test_column_alias_lists_are_rejected(catalog: Catalog, asof: datetime, sql: str) -> None:
    """The checks follow columns by name; an alias list renames them by position."""
    assert "column_alias_list" in codes(catalog, asof, sql)


@pytest.mark.parametrize(
    "sql",
    [
        # A CTE in one subquery does not cover the same name in a sibling.
        "SELECT email, (SELECT string_agg(nspname, ',') FROM pg_namespace) AS leak, "
        "(SELECT min(fan_id) FROM (WITH pg_namespace AS (SELECT 1 AS fan_id) "
        "SELECT fan_id FROM pg_namespace) z) AS decoy FROM marketing_contacts",
        # A CTE's body does not see itself, nor the CTEs after it.
        "WITH pg_class AS (SELECT count(*) AS n FROM pg_class) "
        "SELECT email FROM marketing_contacts, pg_class",
        "WITH a AS (SELECT * FROM pg_roles), pg_roles AS (SELECT email FROM marketing_contacts) "
        "SELECT email FROM marketing_contacts",
    ],
)
def test_a_cte_name_covers_only_its_scope(catalog: Catalog, asof: datetime, sql: str) -> None:
    assert "unknown_dataset" in codes(catalog, asof, sql)


@pytest.mark.parametrize(
    "sql",
    [
        "WITH c AS (SELECT email FROM marketing_contacts) SELECT email FROM c",
        "WITH a AS (SELECT email FROM marketing_contacts), b AS (SELECT email FROM a) "
        "SELECT email FROM b",
        "WITH c AS (SELECT email FROM marketing_contacts) "
        "SELECT email FROM c WHERE email IN (SELECT email FROM c)",
        "SELECT s.email FROM (WITH c AS (SELECT email FROM marketing_contacts) "
        "SELECT email FROM c) s",
    ],
)
def test_a_cte_in_scope_is_read(catalog: Catalog, asof: datetime, sql: str) -> None:
    check(catalog, asof, sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT upper(email) AS email FROM marketing_contacts",
        "SELECT lower(trim(email)) AS email FROM marketing_contacts",
        "SELECT CAST(email AS TEXT) AS email FROM marketing_contacts",
        "SELECT (email || 'k7') AS email FROM marketing_contacts",
        "WITH a AS (SELECT email AS e FROM marketing_contacts) SELECT e AS email FROM a",
        "WITH a AS (SELECT upper(email) AS email FROM marketing_contacts) SELECT email FROM a",
    ],
)
def test_the_key_is_selected_as_it_is(catalog: Catalog, asof: datetime, sql: str) -> None:
    """Each wording of the key would give the same people new noise."""
    assert "key_transform" in codes(catalog, asof, sql)


def test_an_id_key_is_selected_as_it_is_too(catalog: Catalog, asof: datetime) -> None:
    with pytest.raises(QueryRejected) as caught:
        validate_query(
            "SELECT fan_id + 0 AS fan_id FROM marketing_contacts",
            catalog=catalog,
            views_schema="padhoc",
            purpose="marketing",
            key_column="fan_id",
            key_type="id",
            asof=asof,
        )
    assert [p["code"] for p in caught.value.details["problems"]] == ["key_transform"]


def test_values_lists_are_rejected(catalog: Catalog, asof: datetime) -> None:
    sql = "SELECT m.email FROM marketing_contacts m JOIN (VALUES ('a@example.org')) AS v(email) ON m.email = v.email"
    assert "forbidden_clause" in codes(catalog, asof, sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT email FROM marketing_contacts WHERE email IS NOT NULL AND first_name IS NULL",
        "SELECT email FROM marketing_contacts WHERE lower(trim(email)) IS NOT NULL",
        "SELECT email FROM marketing_contacts WHERE NULLIF(CAST(email AS TEXT), '') IS NOT NULL",
        "SELECT m.email FROM marketing_contacts m JOIN marketing_contacts n ON lower(m.email) = lower(n.email)",
        "SELECT email FROM marketing_contacts WHERE email IN (SELECT email FROM marketing_contacts WHERE country = 'NL')",
        "SELECT email, count(DISTINCT first_name) AS names FROM marketing_contacts GROUP BY email HAVING count(DISTINCT first_name) > 1",
        "WITH n AS (SELECT fan_id, count(DISTINCT email) AS c FROM marketing_contacts GROUP BY fan_id) SELECT m.email FROM marketing_contacts m JOIN n ON n.fan_id = m.fan_id WHERE n.c > 1",
        "SELECT email, upper(first_name) AS fn FROM marketing_contacts ORDER BY email",
        "SELECT email FROM marketing_contacts WHERE fan_id = 12 AND internal_score > 0.7",
    ],
)
def test_sensitive_columns_may_be_compared_with_data(
    catalog: Catalog, asof: datetime, sql: str
) -> None:
    check(catalog, asof, sql, purpose="marketing")


def test_derived_sensitive_outputs_are_reported(catalog: Catalog, asof: datetime) -> None:
    result = check(
        catalog, asof, "SELECT email, upper(first_name) AS fn, country FROM marketing_contacts"
    )
    assert result.sensitive_columns == ["email", "fn"]


def test_segments_written_by_admins_may_filter_on_pii(asof: datetime) -> None:
    catalog = Catalog.model_validate(
        {
            "datasets": [
                {
                    "name": "contacts",
                    "purposes": ["marketing"],
                    "columns": [{"name": "email", "pii": True}],
                }
            ],
            "segments": [{"slug": "club_staff", "definition": "email LIKE '%@club.example'"}],
        }
    )
    result = check(catalog, asof, "SELECT email FROM contacts WHERE NOT {{segment:club_staff}}")
    assert "LIKE '%@club.example'" in result.resolved


def test_id_keys_are_not_sensitive_unless_marked(catalog: Catalog, asof: datetime) -> None:
    result = validate_query(
        "SELECT fan_id FROM marketing_contacts WHERE fan_id IN (1, 2, 3)",
        catalog=catalog,
        views_schema="padhoc",
        purpose="marketing",
        key_column="fan_id",
        key_type="id",
        asof=asof,
    )
    assert result.sensitive_columns == []


def test_duplicate_outputs_are_found_in_linear_time(catalog: Catalog, asof: datetime) -> None:
    """The duplicate-output scan called list.count once per output: 8,000 outputs (a 56 KB
    statement) held the API's event loop for over half a second, and it grew quadratically."""
    import time

    many = "SELECT " + ", ".join(["email"] * 8000) + " FROM marketing_contacts"
    started = time.perf_counter()
    with pytest.raises(QueryRejected) as caught:
        check(catalog, asof, many)
    elapsed = time.perf_counter() - started
    assert {p["code"] for p in caught.value.details["problems"]} == {"duplicate_output"}
    linear = "SELECT " + ", ".join(["email"] * 1000) + " FROM marketing_contacts"
    started = time.perf_counter()
    with pytest.raises(QueryRejected):
        check(catalog, asof, linear)
    # Eight times the outputs take about eight times as long, not sixty-four.
    assert elapsed < 20 * (time.perf_counter() - started) + 0.05
