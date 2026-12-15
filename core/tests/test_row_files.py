"""Files of rows (ADR 0016) without a database: the SQL Padhoc writes, what sealing keeps and
publishes, what a rendition lets leave, and erasure."""

from __future__ import annotations

import csv
import io
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from padhoc import MembershipIndex, verify_snapshot_dir
from padhoc_core.adapters.base import ColumnInfo, StreamHeader
from padhoc_core.catalog.schema import Catalog
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.definitions import Dialect, RowFile, compile_rows, describe_list, parse_list
from padhoc_core.disclosure import COUNT_SPREAD, Perturber
from padhoc_core.errors import QueryRejected, ValidationFailed
from padhoc_core.renditions import ROWS_CSV, Recipe, RenderInput, recipe_for, render
from padhoc_core.replay import filter_rows, rows_from_parquet
from padhoc_core.report import AGENT_VIEW, CELL_KEY
from padhoc_core.rowfiles import RowCounts, record_text
from padhoc_core.sealing import SealInput, seal
from padhoc_core.sqlcheck import validate_query
from padhoc_core.storage import MemoryStorage, snapshot_prefix

ROOT = Path(__file__).resolve().parents[2]
WS = "00000000-0000-4000-8000-000000000001"
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
PG = Dialect("postgres")


def demo_catalog(**order_fields: Any) -> Catalog:
    """The demo catalog, with fan_orders opened for files of rows."""
    raw = yaml.safe_load((ROOT / "examples" / "fanalists-demo" / "catalog.yaml").read_text())
    for dataset in raw["datasets"]:
        if dataset["name"] == "fan_orders":
            dataset.update({"row_column": "order_id", **order_fields})
    raw["datasets"].append(
        {
            "name": "order_lines",
            "purposes": ["marketing"],
            "person_column": "fan_id",
            "row_column": "line_id",
            "columns": [
                {"name": "line_id", "type": "integer"},
                {"name": "fan_id", "type": "integer"},
                {"name": "email", "type": "text", "pii": True},
                {"name": "amount", "type": "number"},
                {"name": "margin", "type": "number", "exportable": False},
            ],
        }
    )
    return Catalog.model_validate(raw)


def compile_(catalog: Catalog, definition: dict[str, Any], purpose: str = "marketing"):
    return compile_rows(
        catalog, parse_list(definition), purpose=purpose, key_column="email", dialect=PG
    )


def problems(catalog: Catalog, definition: dict[str, Any]) -> set[str]:
    with pytest.raises(QueryRejected) as caught:
        compile_(catalog, definition)
    return {p["code"] for p in caught.value.details["problems"]}


MONTH = [
    {"field": "ordered_at", "gte": "2026-11-01"},
    {"field": "ordered_at", "lt": "2026-12-01"},
]


def test_rows_without_the_key_get_it_from_the_people_dataset() -> None:
    catalog = demo_catalog()
    definition = {
        "per": "row",
        "dataset": "fan_orders",
        "where": MONTH,
        "columns": ["amount", "category", "ordered_at"],
    }
    compiled = compile_(catalog, definition)
    assert compiled.columns == ["amount", "category", "ordered_at"], "only these leave"
    assert compiled.rows == RowFile(
        dataset="fan_orders",
        row_column="order_id",
        people="marketing_contacts",
        hidden=["email", "order_id"],
        warnings=compiled.rows.warnings if compiled.rows else [],
    )
    assert "LEFT JOIN marketing_contacts AS padhoc_people ON padhoc_people.fan_id = " in (
        compiled.sql
    )
    assert "(padhoc_people.email IS NOT NULL OR (fan_orders.fan_id IS NULL))" in compiled.sql
    assert "fan_orders.order_id IS NOT NULL" in compiled.sql
    assert compiled.rows and "left out" in compiled.rows.warnings[0]
    validated = validate_query(
        compiled.sql,
        catalog=catalog,
        views_schema="padhoc",
        purpose="marketing",
        key_column="email",
        key_type="email",
        asof=NOW,
        hidden_outputs=frozenset(compiled.rows.hidden),
    )
    assert validated.output_columns == ["amount", "category", "ordered_at", "email", "order_id"]
    text = describe_list(catalog, parse_list(definition), dataset="fan_orders")
    assert text.startswith("Every row of fan_orders where ordered_at is at least 2026-11-01")
    assert "Only these columns leave: amount, category, ordered_at" in text


def test_rows_that_hold_the_key_need_no_join() -> None:
    catalog = demo_catalog()
    compiled = compile_(
        catalog,
        {"per": "row", "dataset": "order_lines", "columns": ["line_id", "email", "amount"]},
    )
    assert "JOIN" not in compiled.sql
    assert compiled.rows and compiled.rows.hidden == [], "key and row column were listed"
    # A line with a fan but no address names a person who could not be indexed.
    assert "(order_lines.email IS NOT NULL OR (order_lines.fan_id IS NULL))" in compiled.sql
    # The row column stays inside even when it may not be exported.
    hidden = compile_(catalog, {"per": "row", "dataset": "order_lines", "columns": ["amount"]}).rows
    assert hidden and hidden.hidden == ["email", "line_id"]


def test_what_a_file_of_rows_refuses() -> None:
    catalog = demo_catalog()
    assert problems(
        catalog, {"per": "row", "dataset": "marketing_contacts", "columns": ["tier"]}
    ) == {"no_row_column"}
    assert problems(catalog, {"per": "row", "columns": ["amount"]}) == {"dataset_required"}
    assert problems(
        catalog,
        {
            "per": "row",
            "dataset": "order_lines",
            "people": "marketing_contacts",
            "columns": ["margin", {"name": "n", "count": "fan_orders"}, "fan_orders.amount"],
        },
    ) == {"people_not_needed", "column_not_exportable", "not_in_a_file_of_rows", "other_dataset"}
    assert problems(catalog, {"per": "row", "dataset": "fan_orders"}) == {"columns_required"}
    with pytest.raises(QueryRejected, match="holdout"):
        parse_list({"per": "row", "dataset": "fan_orders", "columns": ["amount"], "holdout": 0.1})
    with pytest.raises(QueryRejected, match="people"):
        parse_list({"dataset": "marketing_contacts", "people": "marketing_contacts"})

    joined_on_other = demo_catalog()
    contacts = joined_on_other.dataset("marketing_contacts")
    assert contacts is not None
    contacts.person_column = None  # the join no longer meets one person per row
    assert problems(
        joined_on_other, {"per": "row", "dataset": "fan_orders", "columns": ["amount"]}
    ) == {"people_join_not_unique"}


# --- sealing -------------------------------------------------------------------------------------

COLUMNS = [
    ColumnInfo("amount", "numeric", "float64"),
    ColumnInfo("category", "text", "string"),
    ColumnInfo("email", "text", "string"),
    ColumnInfo("order_id", "int8", "int64"),
]
ROWS = RowFile(
    dataset="fan_orders",
    row_column="order_id",
    people="marketing_contacts",
    hidden=["email", "order_id"],
)


def _spec(snapshot_id: str, catalog: Catalog, **changes: Any) -> SealInput:
    spec = SealInput(
        snapshot_id=snapshot_id,
        snapshot_number=1,
        workspace_id=WS,
        parent_id=None,
        derivation=None,
        created_at=NOW,
        asof=NOW,
        source={"id": "src", "slug": "demo", "type": "postgres"},
        catalog_ref={"template": "t", "version": 1},
        catalog=catalog,
        purpose="marketing",
        query_text="(compiled)",
        resolved_query="(compiled)",
        query_sha256="0" * 64,
        key_column="email",
        key_type="email",
        default_country=None,
        ttl_days=7,
        expires_at=NOW + timedelta(days=7),
        sensitive_columns=["email"],
        k_anonymity=3,
        rows=ROWS,
        chunk_rows=4,
        part_rows=5,
    )
    return replace(spec, **changes)


def _lines() -> list[tuple[Any, ...]]:
    """Five buyers with 1 to 5 lines (15 lines), three counter sales without a buyer, one line
    repeated by the view and one with a broken address."""
    lines: list[tuple[Any, ...]] = []
    order = 0
    for buyer in range(5):
        for _ in range(buyer + 1):
            order += 1
            lines.append((10.0 * order, "merchandise", f"Buyer{buyer}@Example.org", order))
    for counter in range(3):
        lines.append((5.0, "food", None if counter else "", 100 + counter))
    lines.append((1.0, "food", "buyer0@example.org", 1))  # the view repeated order 1
    lines.append((1.0, "food", "broken", 200))
    return lines


def _stream(lines: list[tuple[Any, ...]]):
    yield StreamHeader(executed_at=NOW, columns=COLUMNS)
    for i in range(0, len(lines), 4):
        yield lines[i : i + 4]


def test_a_file_of_rows_seals_with_its_people_in_the_index(
    keyring: WorkspaceKeyring, tmp_path: Path
) -> None:
    storage = MemoryStorage()
    catalog = demo_catalog()
    result = seal(_stream(_lines()), spec=_spec("file", catalog), storage=storage, keyring=keyring)
    assert (result.row_count, result.duplicate_rows, result.invalid_rows) == (18, 1, 1)
    assert result.membership["entries"] == 5, "one entry per buyer, however many lines"
    manifest = result.manifest
    assert manifest["padhoc_manifest_version"] == "1.1"
    assert manifest["grain"] == {
        "per": "row",
        "dataset": "fan_orders",
        "row_column": "order_id",
        "columns": ["amount", "category"],
    }
    assert manifest["dedupe"] == {"rule": "first-row-wins", "on": "row_column"}

    prefix = snapshot_prefix(WS, "file")
    local = tmp_path / "file"
    for key in storage.list_keys(prefix):
        target = local / key[len(prefix) :]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(storage.get_bytes(key))
    assert verify_snapshot_dir(local, public_key=keyring.public_key_b64).rows == 18
    index = MembershipIndex.from_path(local / "membership.bin")
    assert index.contains_key(keyring.hmac_key, "buyer4@example.org")

    report = result.report
    assert report["per"] == "row"
    assert report["people"] == {"count": 5, "unnamed_rows": 3}
    assert report["kept_inside"] == ["email", "order_id"]
    assert report["columns"] == ["amount", "category"]
    assert all(set(example) == {"amount", "category"} for example in report["examples"])
    assert any("the same order_id" in warning for warning in report["warnings"])

    view = report[AGENT_VIEW]
    counts = RowCounts.from_contributions(
        Counter(
            {f"Buyer{b}@Example.org": b + 1 for b in range(5)}
            | {"row:100": 1, "row:101": 1, "row:102": 1}
        ),
        Perturber.for_workspace(keyring).salt,
    )
    assert report[CELL_KEY] == counts.cell_key, "the same contributors a preview counts in SQL"
    assert abs(view["people"]["count"] - 8) <= COUNT_SPREAD
    assert counts.top_two / counts.rows < 0.8, "not dominated, so the rows are shown"
    assert abs(view["rows"]["count"] - 18) <= counts.largest
    assert view["distributions"] == {} and view["distributions_withheld"]
    assert view["rows"]["invalid"] is None and view["rows"]["duplicates"] is None
    assert "@" not in str(view["examples"]) and "order_id" not in str(view["examples"])
    assert not any(str(n) in str(view["warnings"]) for n in (18, 15)), "no exact counts"


def test_record_text_matches_the_sql_one() -> None:
    assert record_text("Buyer@Example.org", 7) == "Buyer@Example.org"
    assert record_text(None, 7) == record_text("", 7) == "row:7"


def test_numbers_about_rows_are_protected_per_person() -> None:
    perturber = Perturber(salt="s" * 32)
    few = RowCounts(people=2, rows=40, largest=30, top_two=40, cell_key=1)
    assert few.published(perturber, 5) == (None, None), "fewer than k people: nothing"
    dominated = RowCounts(people=6, rows=100, largest=70, top_two=90, cell_key=12345)
    people, rows = dominated.published(perturber, 5)
    assert people is not None and rows is None, "two buyers make up the rows"
    spread = RowCounts(people=50, rows=120, largest=4, top_two=8, cell_key=99)
    people, rows = spread.published(perturber, 5)
    assert people is not None and abs(people - 50) <= COUNT_SPREAD
    assert rows is not None and abs(rows - 120) <= 4 and rows >= people


def test_erasure_drops_every_row_of_a_person(keyring: WorkspaceKeyring) -> None:
    storage = MemoryStorage()
    catalog = demo_catalog()
    parent = seal(_stream(_lines()), spec=_spec("p", catalog), storage=storage, keyring=keyring)
    rows = rows_from_parquet(
        storage, snapshot_prefix(WS, "p"), parent.files, parent.columns, executed_at=NOW
    )
    filtered = filter_rows(
        rows,
        key_index=2,
        keyring=keyring,
        key_type="email",
        default_country=None,
        remove={keyring.membership_hmac("buyer4@example.org")},
    )
    child = seal(
        filtered,
        spec=_spec("c", catalog, parent_id="p"),
        storage=storage,
        keyring=keyring,
        parent_membership=storage.get_bytes(snapshot_prefix(WS, "p") + "membership.bin"),
    )
    assert child.row_count == 18 - 5, "all five lines of the buyer, and only those"
    assert child.report["people"] == {"count": 4, "unnamed_rows": 3}
    assert child.report["diff"] == {"parent_id": "p", "added": 0, "removed": 1, "unchanged": 4}


# --- leaving -------------------------------------------------------------------------------------


def _recipe(dest_type: str, **config: Any) -> Recipe | None:
    return recipe_for(
        dest_type=dest_type,
        config=config,
        attribute_mapping={"category": "kind"},
        key_column="email",
        key_type="email",
        columns=["amount", "category"],
        rows=True,
    )


def test_a_file_of_rows_leaves_only_as_its_listed_columns() -> None:
    s3 = _recipe("s3", format="parquet")
    assert s3 == Recipe(
        ROWS_CSV, 1, {"columns": [["amount", "amount"], ["category", "kind"]], "single_file": False}
    ), "never the sealed Parquet, which holds the key"
    feed = _recipe("feed")
    assert feed is not None and feed.params["single_file"] is True
    assert _recipe("agent", platform="other") is not None
    for refused in (
        ("brevo", {}),
        ("resend", {}),
        ("pull", {}),
        ("agent", {"platform": "meta"}),
    ):
        with pytest.raises(ValidationFailed) as caught:
            _recipe(refused[0], **refused[1])
        assert caught.value.code == "rows_not_accepted"


def test_the_rendition_holds_every_row_and_no_key(keyring: WorkspaceKeyring) -> None:
    storage = MemoryStorage()
    sealed = seal(
        _stream(_lines()), spec=_spec("r", demo_catalog()), storage=storage, keyring=keyring
    )
    recipe = _recipe("s3")
    assert recipe is not None
    rows = rows_from_parquet(
        storage, snapshot_prefix(WS, "r"), sealed.files, sealed.columns, executed_at=NOW
    )
    rendered = render(
        rows,
        spec=RenderInput(
            rendition_id="r1",
            workspace_id=WS,
            snapshot_id="r",
            snapshot_number=1,
            snapshot_fingerprint=sealed.fingerprint,
            delivery_id="d1",
            destination={"slug": "partner", "type": "s3"},
            recipe=recipe,
            key_column="email",
            key_type="email",
            created_at=NOW,
            expires_at=NOW + timedelta(days=7),
        ),
        storage=storage,
        keyring=keyring,
    )
    assert rendered.header == ["amount", "kind"]
    assert (rendered.row_count, rendered.skipped_count) == (18, 0), "counter sales too"
    data = b"".join(
        storage.get_bytes(f"{snapshot_prefix(WS, 'r')}renditions/r1/{entry['path']}")
        for entry in rendered.files
    ).decode()
    assert "@" not in data and "broken" not in data
    assert len(list(csv.reader(io.StringIO(data)))) == 18 + len(rendered.files)
