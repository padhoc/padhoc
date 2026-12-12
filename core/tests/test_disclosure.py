"""Number protection (ADR 0013): small cells withheld, consistent noise, dominance rule, and the
function allow-list the compiler and agent SQL share."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
import sqlglot

from padhoc_core.catalog.schema import Catalog
from padhoc_core.definitions.questions import CompiledQuestion, Dimension, MeasureSpec
from padhoc_core.disclosure import COUNT_SPREAD, Perturber, Tally, protect_cells, record_key
from padhoc_core.errors import QueryRejected
from padhoc_core.report import ColumnPolicy, ReportBuilder
from padhoc_core.sqlcheck import validate_query
from padhoc_core.sqlfunctions import disallowed_functions

PERTURBER = Perturber(salt="0123456789abcdef")


def test_counts_move_a_little_the_same_way_every_time() -> None:
    seen = set()
    for cell_key in range(500):
        published = PERTURBER.count(1000, cell_key)
        assert abs(published - 1000) <= COUNT_SPREAD
        assert published == PERTURBER.count(1000, cell_key)
        seen.add(published)
    assert seen == set(range(1000 - COUNT_SPREAD, 1000 + COUNT_SPREAD + 1))
    assert PERTURBER.count(0, 7) == 0
    assert all(PERTURBER.count(1, key) >= 1 for key in range(200))


def test_totals_move_by_up_to_the_largest_contribution() -> None:
    for cell_key in range(200):
        assert abs(PERTURBER.total(5000.0, 120.0, cell_key, "amount") - 5000.0) <= 120.0
    assert PERTURBER.dominated(top_two=900, absolute_total=1000)
    assert not PERTURBER.dominated(top_two=500, absolute_total=1000)


def test_record_keys_match_the_sql() -> None:
    # The SQL is md5(salt || key), hex digits 9-16 as an unsigned 32-bit number.
    assert record_key("0123456789abcdef", "a@example.org") == int(
        __import__("hashlib").md5(b"0123456789abcdefa@example.org").hexdigest()[8:16], 16
    )
    tally = Tally()
    for key in ("a", "b", "c"):
        tally.add("NL", record_key("s", key))
    again = Tally()
    for key in ("c", "a", "b"):
        again.add("NL", record_key("s", key))
    assert tally.keys == again.keys, "a cell key depends on who is in it, not on the order"


def _compiled() -> CompiledQuestion:
    return CompiledQuestion(
        sql="",
        dataset="people",
        related="orders",
        dimensions=[Dimension("tier", "tier", "column")],
        measures=[
            MeasureSpec("people", "people", "people"),
            MeasureSpec("orders_count", "orders:count", "rows"),
            MeasureSpec("orders_amount_sum", "orders.amount:sum", "sum", value=0),
        ],
        values=["orders.amount"],
    )


COLUMNS = [
    "__d0",
    "__people",
    "__ck",
    "__rows_sum",
    "__rows_top1",
    "__rows_top2",
    "__s0",
    "__a0",
    "__m0",
    "__t0",
    "__n0",
]


def _row(tier: str, people: int, amount: float, top1: float, top2: float) -> tuple[Any, ...]:
    return (tier, people, 12345, people * 2, 3, 6, amount, amount, top1, top2, people)


def test_cells_below_k_and_dominated_totals_are_withheld() -> None:
    answer = protect_cells(
        _compiled(),
        COLUMNS,
        [
            _row("gold", 3, 300.0, 120.0, 200.0),
            _row("silver", 50, 5000.0, 4000.0, 4500.0),
            _row("bronze", 80, 8000.0, 150.0, 290.0),
            (None, 0, 0, 0, 0, 0, None, None, None, None, 0),
        ],
        perturber=PERTURBER,
        k=10,
    )
    assert "withheld_cells" not in answer
    assert answer["withheld"] == "groups with fewer than 10 people are not shown"
    assert [cell["tier"] for cell in answer["cells"]] == ["bronze", "silver"]
    bronze, silver = answer["cells"]
    assert silver["orders_amount_sum"] is None, "one person makes up most of the total"
    assert abs(bronze["orders_amount_sum"] - 8000.0) <= 150.0
    assert abs(bronze["people"] - 80) <= COUNT_SPREAD
    assert answer["withheld_values"] == 1


def test_preview_reports_perturb_every_count() -> None:
    report = ReportBuilder(
        columns=["email", "tier"],
        key_column="email",
        key_type="email",
        policies={"email": ColumnPolicy(pii=True), "tier": ColumnPolicy(enumerated=True)},
        k_anonymity=5,
        perturber=PERTURBER,
    )
    for n in range(40):
        report.observe(
            {"email": f"p{n}@example.org", "tier": "gold" if n % 4 else None}, f"p{n}@example.org"
        )
    built = report.build(
        total_rows=40,
        invalid_rows=0,
        duplicate_rows=0,
        source_rows=40,
        warnings=[],
        true_rows=40,
    )
    gold = built["distributions"]["tier"]["values"][0]["count"]
    assert abs(gold - 30) <= COUNT_SPREAD and built["perturbed"] is True
    assert abs(built["distributions"]["tier"]["nulls"] - 10) <= COUNT_SPREAD


def _question_without_dimensions() -> tuple[CompiledQuestion, list[str]]:
    compiled = CompiledQuestion(
        sql="",
        dataset="people",
        related=None,
        dimensions=[],
        measures=[MeasureSpec("people", "people", "people")],
    )
    return compiled, ["__people", "__ck", "__rows_sum", "__rows_top1", "__rows_top2"]


def test_nobody_looks_like_a_few_people() -> None:
    """A question without dimensions returns one row even for nobody: zero people and three
    people must give the same answer and the same warnings."""
    from padhoc_core.services.questions import _warnings

    compiled, columns = _question_without_dimensions()
    nobody = protect_cells(compiled, columns, [(0, 0, 0, 0, 0)], perturber=PERTURBER, k=10)
    few = protect_cells(compiled, columns, [(3, 987654, 3, 1, 2)], perturber=PERTURBER, k=10)
    none_at_all = protect_cells(compiled, columns, [], perturber=PERTURBER, k=10)
    assert nobody == few == none_at_all and nobody["cells"] == []
    assert _warnings(nobody) == _warnings(few) and _warnings(nobody)
    assert all("withheld_cells" not in answer for answer in (nobody, few))


def _preview_builder(k: int = 5) -> ReportBuilder:
    return ReportBuilder(
        columns=["email", "tier"],
        key_column="email",
        key_type="email",
        policies={"email": ColumnPolicy(pii=True), "tier": ColumnPolicy(enumerated=True)},
        k_anonymity=k,
        perturber=PERTURBER,
    )


def test_an_empty_preview_looks_like_a_small_one() -> None:
    def rows(true: int) -> dict[str, Any]:
        built = _preview_builder().build(
            total_rows=PERTURBER.count(true, 4242),
            invalid_rows=0,
            duplicate_rows=0,
            source_rows=PERTURBER.count(true, 4242),
            warnings=[],
            withhold_counts=True,
            true_rows=true,
        )
        assert built["suppressed"] is True and built["distributions"] == {}
        return dict(built["rows"])

    assert (
        rows(0)
        == rows(3)
        == {
            "count": None,
            "fewer_than": 5,
            "source_rows": None,
            "invalid": None,
            "duplicates": None,
            "invalid_reasons": {},
        }
    )


def test_one_set_of_people_gets_one_noise() -> None:
    """Everyone is gold: the gold count, the list count and the SQL total are the same people,
    so they are one number, and the record keys hash the key as the source returned it."""
    raw = [f" P{n}@Example.org" for n in range(40)]
    report = _preview_builder()
    for key in raw:
        normalized = key.strip().lower()
        report.observe({"email": normalized, "tier": "gold"}, normalized, key)
    sql_key = sum(record_key(PERTURBER.salt, key) for key in raw) % 2**32
    assert report.cell_key == sql_key
    built = report.build(
        total_rows=40, invalid_rows=0, duplicate_rows=0, source_rows=40, warnings=[], true_rows=40
    )
    gold = built["distributions"]["tier"]["values"][0]["count"]
    assert gold == PERTURBER.count(40, sql_key)
    assert report.published_counts(valid=40, invalid=0, duplicates=0)[0] == gold
    assert report.published_source_rows(40) == gold
    domain = built["distributions"]["_email_domain"]["values"][0]["count"]
    assert domain == gold


def test_perturbed_distributions_fold_values_below_k() -> None:
    report = _preview_builder(k=5)
    for n in range(40):
        email = f"p{n}@example.org" if n < 38 else f"p{n}@rare.example"
        report.observe({"email": email, "tier": "gold" if n < 37 else "platinum"}, email, email)
    perturbed = report.build(
        total_rows=40, invalid_rows=0, duplicate_rows=0, source_rows=40, warnings=[], true_rows=40
    )
    tier = perturbed["distributions"]["tier"]
    assert [v["value"] for v in tier["values"]] == ["gold"] and tier["distinct"] is None
    assert tier["other"] is None, "three platinum people are fewer than k, like nobody"
    domains = perturbed["distributions"]["_email_domain"]
    assert [v["value"] for v in domains["values"]] == ["example.org"]
    assert domains["distinct"] is None and domains["other"] is None

    exact = report.build(
        total_rows=40,
        invalid_rows=0,
        duplicate_rows=0,
        source_rows=40,
        warnings=[],
        perturb=False,
    )
    assert "perturbed" not in exact
    assert exact["distributions"]["tier"]["values"] == [
        {"value": "gold", "count": 37},
        {"value": "platinum", "count": 3},
    ]
    assert exact["distributions"]["tier"]["distinct"] == 2
    assert exact["distributions"]["_email_domain"]["distinct"] == 2


def test_functions_come_from_an_allow_list() -> None:
    tree = sqlglot.parse_one(
        "SELECT lower(email), date_trunc('month', created_at), pg_sleep(1), dblink('x', 'y') "
        "FROM t WHERE a AND b OR c",
        read="postgres",
    )
    assert disallowed_functions(tree) == ["PG_SLEEP", "DBLINK"]


def test_agent_sql_may_not_call_unlisted_functions(catalog: Catalog) -> None:
    with pytest.raises(QueryRejected) as error:
        validate_query(
            "SELECT email FROM marketing_contacts WHERE pg_column_size(country) > 2",
            catalog=catalog,
            views_schema="padhoc",
            purpose="marketing",
            key_column="email",
            asof=datetime(2026, 11, 15, tzinfo=UTC),
        )
    assert error.value.details["problems"][0]["code"] == "function_not_allowed"


def test_a_cte_can_read_an_earlier_cte(catalog: Catalog) -> None:
    validated = validate_query(
        "WITH a AS (SELECT email, country FROM marketing_contacts), "
        "b AS (SELECT email FROM a WHERE country = 'NL') SELECT email FROM b",
        catalog=catalog,
        views_schema="padhoc",
        purpose="marketing",
        key_column="email",
        asof=datetime(2026, 11, 15, tzinfo=UTC),
    )
    assert validated.output_columns == ["email"]


def test_the_k_threshold_moves_with_the_noise() -> None:
    """Decided on the exact count, k-1 people never showed and k always did, so a set tuned to
    k-1 people answered for one more person with certainty. A count is now shown when it is at
    least k and stays at least k after the noise: below k never, near k depending on who is
    counted, well above k always."""
    k, keys = 10, range(500)
    assert not any(PERTURBER.shown(k - 1, key, k) for key in keys)
    at_k = {PERTURBER.shown(k, key, k) for key in keys}
    assert at_k == {True, False}
    assert all(PERTURBER.shown(k + COUNT_SPREAD, key, k) for key in keys)

    compiled, columns = _question_without_dimensions()
    shown = {
        bool(
            protect_cells(compiled, columns, [(k, key, k, 1, 2)], perturber=PERTURBER, k=k)["cells"]
        )
        for key in keys
    }
    assert shown == {True, False}
    for key in keys:
        answer = protect_cells(compiled, columns, [(k - 1, key, 9, 1, 2)], perturber=PERTURBER, k=k)
        assert answer["cells"] == []


def test_a_preview_at_k_is_withheld_when_its_noise_takes_it_below() -> None:
    builder = _preview_builder(k=5)
    published = {
        builder.build(
            total_rows=PERTURBER.count(5, key),
            invalid_rows=0,
            duplicate_rows=0,
            source_rows=0,
            warnings=[],
            withhold_counts=True,
            true_rows=5,
        )["suppressed"]
        for key in range(200)
    }
    assert published == {True, False}


def test_no_one_and_one_person_read_the_same() -> None:
    """Zero stayed exactly zero and one person showed as 1 to 3, so a list of k people plus
    'the target, if the condition holds' answered for the target without noise."""

    def other_and_nulls(rare: int, salt: str) -> tuple[object, object]:
        report = ReportBuilder(
            columns=["email", "tier"],
            key_column="email",
            key_type="email",
            policies={"email": ColumnPolicy(pii=True), "tier": ColumnPolicy(enumerated=True)},
            k_anonymity=5,
            perturber=Perturber(salt=salt),
        )
        for n in range(20 + rare):
            email = f"{salt}{n}@example.org"
            tier = None if n >= 20 else "gold"
            report.observe({"email": email, "tier": tier or ("rare" if n % 2 else None)}, email)
        built = report.build(
            total_rows=20 + rare, invalid_rows=0, duplicate_rows=0, source_rows=0, warnings=[]
        )
        tier_view = built["distributions"]["tier"]
        return tier_view["other"], tier_view["nulls"]

    for salt in (f"s{i}" for i in range(50)):
        assert other_and_nulls(0, salt) == other_and_nulls(1, salt) == other_and_nulls(2, salt)
        assert other_and_nulls(0, salt) == (None, None)
