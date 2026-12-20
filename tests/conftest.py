"""Shared pytest fixtures: import path, CLI runner and synthetic document fixtures."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / "doreader"
SCRIPTS_DIR = SKILL_DIR / "scripts"
ENTRYPOINT = SCRIPTS_DIR / "doreader.py"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
SCHEMA_PATH = Path(__file__).resolve().parent / "schema" / "envelope.schema.json"

# Make the package importable without installation, and keep it ahead of the
# repo-root ``doreader/`` skill folder (which would otherwise be a namespace package).
for path in (SCRIPTS_DIR, FIXTURES_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import generate_fixtures  # noqa: E402


@dataclass
class CliResult:
    code: int
    stdout: str
    stderr: str
    args: list[str]

    def json(self) -> dict[str, Any]:
        return json.loads(self.stdout)


def run_cli(
    *args: str,
    cwd: Path | None = None,
    entrypoint: Path = ENTRYPOINT,
    env: dict[str, str] | None = None,
    python_flags: tuple[str, ...] = (),
) -> CliResult:
    """Run the skill entrypoint in a subprocess and capture UTF-8 output."""

    full_env = os.environ.copy()
    full_env["PYTHONIOENCODING"] = "utf-8"
    full_env.pop("DOREADER_LOG", None)
    if env:
        full_env.update(env)
    argv = [sys.executable, *python_flags, str(entrypoint), *args]
    proc = subprocess.run(
        argv,
        capture_output=True,
        cwd=str(cwd or ROOT),
        env=full_env,
        timeout=120,
        check=False,
    )
    return CliResult(
        code=proc.returncode,
        stdout=proc.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n"),
        stderr=proc.stderr.decode("utf-8", errors="replace").replace("\r\n", "\n"),
        args=list(args),
    )


@pytest.fixture(scope="session")
def schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def validate_envelope(schema):
    """Return a callable that asserts an envelope conforms to the JSON Schema."""

    validator = Draft202012Validator(schema)

    def _validate(envelope: dict[str, Any]) -> dict[str, Any]:
        errors = sorted(validator.iter_errors(envelope), key=lambda err: list(err.path))
        assert not errors, "Envelope tidak valid: " + "; ".join(
            f"{list(err.path)}: {err.message}" for err in errors
        )
        return envelope

    return _validate


@pytest.fixture(scope="session")
def samples(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Synthetic PDF/DOCX/ZIP/OLE fixtures generated once per test session."""

    out_dir = tmp_path_factory.mktemp("doreader-fixtures")
    generate_fixtures.generate_all(out_dir)
    return out_dir


@pytest.fixture(scope="session")
def cli():
    return run_cli
