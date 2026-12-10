from __future__ import annotations

import pytest

from padhoc_core.catalog.introspect import draft_from_rows, map_type
from padhoc_core.catalog.schema import Catalog, catalog_from_yaml, catalog_to_yaml

YAML = """
name: Demo
datasets:
  - name: contacts
    purposes: [marketing]
    columns:
      - { name: email, pii: true }
      - { name: country, allowed_values: [NL, BE] }
      - { name: score, type: number, exportable: false }
segments:
  - slug: dutch
    definition: "country = 'NL'"
    datasets: [contacts]
example_queries:
  - { name: Dutch, purpose: marketing, query: "SELECT email FROM contacts WHERE {{segment:dutch}}" }
"""


def test_yaml_roundtrip() -> None:
    catalog = catalog_from_yaml(YAML)
    assert catalog.dataset("contacts") is not None
    assert catalog.segment("dutch") is not None
    again = catalog_from_yaml(catalog_to_yaml(catalog))
    assert again == catalog


def test_describe_never_leaks_definitions_by_purpose() -> None:
    catalog = catalog_from_yaml(YAML)
    described = catalog.describe(purposes=["service"])
    assert described["datasets"] == []
    described = catalog.describe()
    assert described["datasets"][0]["columns"][2] == {
        "name": "score",
        "type": "number",
        "exportable": False,
        "pii": False,
    }
    dataset = catalog.describe_dataset("contacts")
    assert dataset is not None and dataset["segments"][0]["slug"] == "dutch"
    assert catalog.describe_dataset("nope") is None


@pytest.mark.parametrize(
    "payload",
    [
        {"datasets": [{"name": "A"}]},
        {"datasets": [{"name": "a", "columns": [{"name": "x"}, {"name": "x"}]}]},
        {"datasets": [{"name": "a"}, {"name": "a"}]},
        {"datasets": [{"name": "a", "relations": [{"to": "b", "join_on": "id"}]}]},
        {"segments": [{"slug": "s", "definition": "1=1", "datasets": ["ghost"]}]},
        {"datasets": [{"name": "a", "columns": [{"name": "x", "unknown": 1}]}]},
        {"datasets": [{"name": "a", "person_column": "ghost", "columns": [{"name": "x"}]}]},
        {"datasets": [{"name": "a", "row_column": "ghost", "columns": [{"name": "x"}]}]},
        {
            "datasets": [
                {"name": "a", "person_column": "x", "row_column": "x", "columns": [{"name": "x"}]}
            ]
        },
    ],
)
def test_invalid_catalogs(payload: dict) -> None:
    with pytest.raises(ValueError):
        Catalog.model_validate(payload)


def test_introspection_draft() -> None:
    views = [{"name": "contacts", "comment": "People"}]
    columns = {
        "contacts": [
            {
                "name": "email",
                "data_type": "character varying(320)",
                "nullable": False,
                "comment": None,
            },
            {"name": "amount", "data_type": "numeric(10,2)", "nullable": True, "comment": "EUR"},
            {"name": "tags", "data_type": "text[]", "nullable": True, "comment": None},
        ]
    }
    catalog = draft_from_rows(views, columns)
    dataset = catalog.datasets[0]
    assert dataset.description == "People"
    assert [c.type for c in dataset.columns] == ["text", "number", "json"]
    assert dataset.columns[0].pii is True and dataset.columns[1].pii is False
    assert dataset.columns[1].description == "EUR"
    assert map_type("timestamp with time zone") == "timestamp"
    assert map_type("weird") == "other"
