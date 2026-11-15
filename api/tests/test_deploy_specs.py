"""The DigitalOcean specs: the Deploy button's template and the doctl spec describe one app, and
every command they run is one the CLI accepts."""

from __future__ import annotations

import shlex
from pathlib import Path
from typing import Any

import pytest
import yaml

from padhoc_api.cli import main

from .conftest import ROOT

TEMPLATE = ROOT / ".do" / "deploy.template.yaml"
DOCTL = ROOT / "deploy" / "digitalocean" / "app.yaml"
PRODUCTION = ROOT / "deploy" / "digitalocean" / "app.production.yaml"


def _load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(path.read_text("utf-8"))
    return data["spec"] if path == TEMPLATE else data


def _without_source(spec: dict[str, Any]) -> dict[str, Any]:
    def strip(component: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in component.items() if k not in ("git", "github")}

    return {
        key: [strip(c) for c in value] if key in ("services", "workers", "jobs") else value
        for key, value in spec.items()
    }


def test_the_button_and_doctl_create_the_same_app() -> None:
    assert _without_source(_load(TEMPLATE)) == _without_source(_load(DOCTL))


def test_the_button_builds_from_the_public_repository() -> None:
    for component in (*_load(TEMPLATE)["services"], *_load(TEMPLATE)["jobs"]):
        assert component["git"] == {
            "repo_clone_url": "https://github.com/padhoc/padhoc.git",
            "branch": "main",
        }


def test_the_one_click_app_needs_only_a_master_key() -> None:
    envs = {e["key"]: e for e in _load(TEMPLATE)["envs"]}
    assert "value" not in envs["PADHOC_MASTER_KEY"]
    assert envs["PADHOC_MASTER_KEY"]["type"] == "SECRET"
    assert all("value" in e for key, e in envs.items() if key != "PADHOC_MASTER_KEY")
    assert envs["PADHOC_STORAGE"]["value"] == "postgres"


@pytest.mark.parametrize("path", [TEMPLATE, DOCTL, PRODUCTION], ids=lambda p: p.name)
def test_run_commands_parse(path: Path) -> None:
    spec = _load(path)
    components = [*spec.get("services", []), *spec.get("jobs", []), *spec.get("workers", [])]
    for component in components:
        program, *args = shlex.split(component["run_command"])
        if program != "padhoc-server":
            assert program == "padhoc-worker"
            continue
        command = main.commands[args[0]]
        command.make_context(args[0], args[1:])
