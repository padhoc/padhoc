"""The quickstart Compose file. Its defaults are in this repository, so whatever they guard
stays on the machine: the bucket, its console and Mailpit listen on 127.0.0.1 unless the
operator opens the bucket on purpose, and the bucket's key pair is one pair, from deploy/.env,
that RustFS and Padhoc both read."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from .conftest import ROOT

COMPOSE = ROOT / "deploy" / "docker-compose.yml"
DEV = ROOT / "deploy" / "docker-compose.dev.yml"
_VARIABLE = re.compile(r"\$\{(\w+)(?::?([-?])([^}]*))?\}")


def render(path: Path, env: dict[str, str]) -> dict[str, Any]:
    """Compose's interpolation for the forms these files use: ``${X}``, ``${X:-default}``."""

    def value(match: re.Match[str]) -> str:
        name, op, arg = match.groups()
        if env.get(name):
            return env[name]
        assert op != "?", f"{name} is required"
        return arg if op == "-" else ""

    rendered: dict[str, Any] = yaml.safe_load(_VARIABLE.sub(value, path.read_text("utf-8")))
    return rendered


def _host_ip(port: str) -> str | None:
    parts = port.split(":")
    return parts[0] if len(parts) == 3 else None


def test_the_bucket_console_and_mail_listen_on_this_machine_only() -> None:
    services = render(COMPOSE, {})["services"]
    assert [_host_ip(p) for p in services["storage"]["ports"]] == ["127.0.0.1", "127.0.0.1"]
    assert [_host_ip(p) for p in services["mailpit"]["ports"]] == ["127.0.0.1"]
    for service in render(DEV, {})["services"].values():
        assert all(_host_ip(p) == "127.0.0.1" for p in service.get("ports", []))


def test_opening_the_bucket_leaves_its_console_closed() -> None:
    ports = render(COMPOSE, {"PADHOC_STORAGE_BIND": "0.0.0.0"})["services"]["storage"]["ports"]
    assert ports == ["0.0.0.0:9000:9000", "127.0.0.1:9001:9001"]


def test_the_bucket_key_pair_comes_from_deploy_env() -> None:
    for env in ({}, {"PADHOC_S3_ACCESS_KEY": "ours", "PADHOC_S3_SECRET_KEY": "s3cr3t-of-ours"}):
        spec = render(COMPOSE, env)
        storage = spec["services"]["storage"]["environment"]
        for name in ("api", "worker", "seed"):
            padhoc = spec["services"][name]["environment"]
            assert padhoc["PADHOC_S3_ACCESS_KEY"] == storage["RUSTFS_ACCESS_KEY"]
            assert padhoc["PADHOC_S3_SECRET_KEY"] == storage["RUSTFS_SECRET_KEY"]
        if env:
            assert storage["RUSTFS_ACCESS_KEY"] == "ours"
            assert storage["RUSTFS_SECRET_KEY"] == "s3cr3t-of-ours"


def test_the_database_password_comes_from_deploy_env() -> None:
    """Padhoc's role is the server's superuser; its password was a literal deploy/.env could not
    change. Postgres and Padhoc now read one value."""
    for env, password in ({}, "padhoc"), ({"PADHOC_POSTGRES_PASSWORD": "0f3a9c"}, "0f3a9c"):
        spec = render(COMPOSE, env)
        assert spec["services"]["postgres"]["environment"]["POSTGRES_PASSWORD"] == password
        for name in ("api", "worker", "seed"):
            url = spec["services"][name]["environment"]["PADHOC_DATABASE_URL"]
            assert url == f"postgresql://padhoc:{password}@postgres:5432/padhoc"
