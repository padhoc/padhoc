from __future__ import annotations

import pytest

from padhoc_core.errors import ValidationFailed
from padhoc_core.services.approval_rules import _failures, normalize_rules


def test_new_rules_get_ids_and_changed_rules_a_new_version() -> None:
    first = normalize_rules([{"purpose": "marketing", "max_rows": 10}])
    assert first[0]["id"] and first[0]["version"] == 1 and first[0]["enabled"] is True
    same = normalize_rules(first, first)
    assert same[0]["version"] == 1
    changed = normalize_rules([{**first[0], "max_change": 0.2}], first)
    assert changed[0]["id"] == first[0]["id"] and changed[0]["version"] == 2
    switched_off = normalize_rules([{**changed[0], "enabled": False}], changed)
    assert switched_off[0]["version"] == 3


def test_rules_are_validated() -> None:
    with pytest.raises(ValidationFailed):
        normalize_rules([{"purpose": "marketing"}])
    with pytest.raises(ValidationFailed):
        normalize_rules([{"purpose": "marketing", "max_rows": 10, "max_change": 2}])


FACTS = {"rows": 50, "columns": ["email"], "purpose": "marketing"}


def test_min_rows_defaults_to_the_k_threshold() -> None:
    rule = {"purpose": "marketing", "max_rows": 1000}
    assert [f["condition"] for f in _failures(rule, FACTS, 100)] == ["min_rows"]
    assert _failures(rule, FACTS, 10) == []


def test_each_condition_explains_itself() -> None:
    rule = {
        "purpose": "analysis",
        "max_rows": 10,
        "columns": ["fan_id"],
        "max_change": 0.1,
        "max_per_day": 1,
    }
    facts = {
        **FACTS,
        "change": {"fraction": 0.34, "approved_at": "2026-10-12T09:00:00+00:00"},
        "rule_approvals_24h": 1,
    }
    failed = {f["condition"]: f["message"] for f in _failures(rule, facts, 5)}
    assert set(failed) == {"purpose", "max_rows", "columns", "max_change", "max_per_day"}
    assert failed["max_change"].startswith(
        "34% changed since the delivery a person approved on 2026-10-12"
    )
