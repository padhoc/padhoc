from __future__ import annotations

from padhoc_core.catalog.schema import Catalog
from padhoc_core.report import MAX_DISTINCT, ReportBuilder, column_policies, standard_warnings
from padhoc_core.rows import RowProcessor, sha256_digest

COLUMNS = ["email", "first_name", "country", "fan_id"]


def _builder(catalog: Catalog, k: int = 3) -> tuple[ReportBuilder, RowProcessor]:
    report = ReportBuilder(
        columns=COLUMNS,
        key_column="email",
        key_type="email",
        policies=column_policies(catalog, COLUMNS),
        k_anonymity=k,
    )
    processor = RowProcessor(
        columns=COLUMNS,
        key_column="email",
        key_type="email",
        default_country=None,
        digest=sha256_digest,
        report=report,
    )
    return report, processor


def test_normalize_dedupe_and_mask(catalog: Catalog) -> None:
    report, processor = _builder(catalog)
    rows = [
        ("Ada@Example.org ", "Ada", "GB", 1),
        ("ada@example.org", "Ada again", "GB", 2),  # duplicate after normalization
        ("not-an-email", "Nobody", "NL", 3),
        (None, "Null", "NL", 4),
        ("grace@example.org", "Grace", "NL", 5),
        ("linus@example.org", "Linus", "NL", 6),
    ]
    kept = [processor.process(row) for row in rows]
    assert [k is not None for k in kept] == [True, False, False, False, True, True]
    assert (
        processor.source_rows,
        processor.valid_rows,
        processor.invalid_rows,
        processor.duplicate_rows,
    ) == (6, 3, 2, 1)
    assert dict(report.invalid_reasons) == {"syntax": 1, "null": 1}
    built = report.build(total_rows=3, invalid_rows=2, duplicate_rows=1, source_rows=6, warnings=[])
    assert built["suppressed"] is False
    assert built["examples"][0] == {
        "email": "a***@example.org",
        "first_name": "A***",
        "country": "GB",
        "fan_id": "1",
    }
    assert built["distributions"]["country"]["values"] == [
        {"value": "NL", "count": 2},
        {"value": "GB", "count": 1},
    ]
    assert built["distributions"]["_email_domain"]["values"] == [
        {"value": "example.org", "count": 3}
    ]
    assert "first_name" not in built["distributions"], "PII columns never get a distribution"
    assert "email" not in built["distributions"]


def test_k_anonymity_suppresses_details(catalog: Catalog) -> None:
    report, processor = _builder(catalog, k=100)
    processor.process(("one@example.org", "One", "NL", 1))
    built = report.build(total_rows=1, invalid_rows=0, duplicate_rows=0, source_rows=1, warnings=[])
    assert built["suppressed"] is True
    assert built["examples"] == [] and built["distributions"] == {}
    assert built["rows"]["count"] == 1


def test_high_cardinality_columns_are_not_listed(catalog: Catalog) -> None:
    report, processor = _builder(catalog)
    for i in range(MAX_DISTINCT + 5):
        processor.process((f"u{i}@example.org", "U", "NL", i))
    built = report.build(
        total_rows=MAX_DISTINCT + 5,
        invalid_rows=0,
        duplicate_rows=0,
        source_rows=MAX_DISTINCT + 5,
        warnings=[],
    )
    assert built["distributions"]["fan_id"] == {"high_cardinality": True, "nulls": 0}
    assert built["distributions"]["country"]["values"] == [
        {"value": "NL", "count": MAX_DISTINCT + 5}
    ]


def test_standard_warnings() -> None:
    assert standard_warnings(total_rows=0, invalid_rows=0, duplicate_rows=0, source_rows=0) == [
        "the snapshot is empty"
    ]
    warnings = standard_warnings(total_rows=90, invalid_rows=5, duplicate_rows=10, source_rows=100)
    assert len(warnings) == 2 and "invalid key" in warnings[0] and "duplicate" in warnings[1]


def test_columns_computed_from_pii_show_nothing(catalog: Catalog) -> None:
    """One character per column, each masked to its first character, would spell out the
    address; a column computed from PII under a name of its own shows nothing, null included."""
    columns = ["email", "first_name", "c02", "c03", "fn", "country"]
    policies = column_policies(catalog, columns, ["email", "first_name", "c02", "c03", "fn"])
    assert [policies[c].hidden for c in columns] == [False, False, True, True, True, False]
    report = ReportBuilder(
        columns=columns, key_column="email", key_type="email", policies=policies, k_anonymity=1
    )
    report.observe(
        {"email": "ada@example.org", "first_name": "Ada", "c02": "d", "c03": None, "fn": "ADA"},
        "ada@example.org",
    )
    example = report.build(
        total_rows=1, invalid_rows=0, duplicate_rows=0, source_rows=1, warnings=[]
    )["examples"][0]
    assert example == {
        "email": "a***@example.org",
        "first_name": "A***",
        "c02": "***",
        "c03": "***",
        "fn": "***",
        "country": None,
    }
