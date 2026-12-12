"""Where a source may point (adapters.targets)."""

from __future__ import annotations

import socket
from typing import Any

import pytest

from padhoc_core.adapters import targets
from padhoc_core.errors import ValidationFailed

ADDRESSES = {
    "db.internal": ["10.0.0.5"],
    "metadata.internal": ["10.0.0.9"],
    "imds.example": ["169.254.169.254"],
    "localhost": ["::1", "127.0.0.1"],
}


@pytest.fixture(autouse=True)
def _dns(monkeypatch: pytest.MonkeyPatch) -> None:
    def lookup(host: str, port: int, *args: Any, **kwargs: Any) -> list[Any]:
        found = ADDRESSES.get(host, [host])
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in found]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)


METADATA = "postgresql://padhoc:padhoc@metadata.internal:5432/padhoc"


def test_private_and_loopback_sources_are_fine() -> None:
    assert targets.check_postgres("db.internal", 5432, "demo", {}, METADATA) == ["10.0.0.5"]
    assert targets.check_postgres("localhost", 5433, "demo", {}, METADATA) == ["::1", "127.0.0.1"]
    # Same server, another database: the quickstart's demo source.
    assert targets.check_postgres("metadata.internal", 5432, "demo", {}, METADATA)


@pytest.mark.parametrize(
    ("host", "port", "dbname", "options"),
    [
        ("metadata.internal", 5432, "padhoc", {}),
        ("10.0.0.9", 5432, "padhoc", {}),
        ("imds.example", 80, "x", {}),
        ("169.254.169.254", 5432, "x", {}),
        ("0.0.0.0", 5432, "x", {}),
        ("/var/run/postgresql", 5432, "x", {}),
        ("db.internal", 5432, "demo", {"passfile": "/etc/passwd"}),
        ("db.internal", 5432, "demo", {"hostaddr": "10.0.0.9"}),
    ],
)
def test_these_targets_are_refused(
    host: str, port: int, dbname: str, options: dict[str, str]
) -> None:
    with pytest.raises(ValidationFailed) as caught:
        targets.check_postgres(host, port, dbname, options, METADATA)
    assert caught.value.code == "source_target_not_allowed"


def test_the_own_database_on_loopback_is_refused_by_any_loopback_name() -> None:
    own = "postgresql://padhoc:padhoc@127.0.0.1:5433/padhoc_test"
    with pytest.raises(ValidationFailed):
        targets.check_postgres("localhost", 5433, "padhoc_test", {}, own)
