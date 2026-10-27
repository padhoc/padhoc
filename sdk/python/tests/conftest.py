from __future__ import annotations

import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[3] / "spec" / "fixtures" / "v1"


@pytest.fixture(scope="session")
def fixtures_dir() -> Path:
    assert (FIXTURES / "manifest.json").is_file(), "run `python spec/fixtures/generate.py` first"
    return FIXTURES


@pytest.fixture(scope="session")
def manifest(fixtures_dir: Path) -> dict:
    return json.loads((fixtures_dir / "manifest.json").read_text("utf-8"))


@pytest.fixture(scope="session")
def signature(fixtures_dir: Path) -> dict:
    return json.loads((fixtures_dir / "signature.json").read_text("utf-8"))


@pytest.fixture(scope="session")
def vectors(fixtures_dir: Path) -> dict:
    return json.loads((fixtures_dir / "vectors.json").read_text("utf-8"))


@pytest.fixture(scope="session")
def public_key(fixtures_dir: Path) -> str:
    return (fixtures_dir / "public_key.txt").read_text().strip()
