from __future__ import annotations

from datetime import UTC, datetime

import pytest

from sealpod_core.catalog.schema import Catalog
from sealpod_core.crypto import WorkspaceKeyring, generate_workspace_keys, open_workspace_keys

MASTER = bytes(range(32))


@pytest.fixture
def catalog() -> Catalog:
    return Catalog.model_validate(
        {
            "name": "test",
            "datasets": [
                {
                    "name": "marketing_contacts",
                    "purposes": ["marketing"],
                    "columns": [
                        {"name": "email", "pii": True},
                        {"name": "first_name", "pii": True},
                        {"name": "country", "allowed_values": ["NL", "BE", "DE"]},
                        {"name": "fan_id", "type": "integer"},
                        {"name": "internal_score", "type": "number", "exportable": False},
                        {"name": "last_event_at", "type": "timestamp"},
                    ],
                },
                {
                    "name": "fan_orders",
                    "purposes": ["marketing", "analysis"],
                    "columns": [
                        {"name": "fan_id", "type": "integer"},
                        {"name": "amount", "type": "number"},
                        {"name": "ordered_at", "type": "timestamp"},
                    ],
                },
                {
                    "name": "finance_only",
                    "purposes": ["analysis"],
                    "columns": [{"name": "fan_id"}, {"name": "email"}],
                },
            ],
            "segments": [
                {"slug": "active_fan", "definition": "last_event_at >= :asof - interval '365 days'"}
            ],
        }
    )


@pytest.fixture
def asof() -> datetime:
    return datetime(2026, 10, 27, 12, 0, tzinfo=UTC)


@pytest.fixture
def keyring() -> WorkspaceKeyring:
    workspace_id = "00000000-0000-4000-8000-000000000001"
    encrypted = generate_workspace_keys(MASTER, workspace_id)
    return open_workspace_keys(MASTER, workspace_id, encrypted)
