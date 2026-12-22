"""E8 acceptance: every CLI error carries directly executable ``next`` steps."""

from __future__ import annotations

import json
from pathlib import Path

from conftest import CliResult
from doreader.cli import _emit_error
from doreader.result import DoreaderError


def _assert_actionable_error(result: CliResult) -> dict:
    assert result.code != 0, f"Seharusnya error: {result.args}"
    envelope = json.loads(result.stdout)
    assert envelope["status"] == "error"
    assert envelope["error"] is not None
    assert envelope["error"]["message"]
    assert envelope["error"]["hint"]
    steps = envelope["error"]["next"]
    assert steps, f"error.next kosong untuk {result.args}"
    assert envelope["next"] == steps
    for step in steps:
        assert isinstance(step, str) and step.strip()
        assert not any(token in step for token in ("<", ">", "...", "…")), step
        assert step.startswith(("doreader", "pip install", "python ")), step
        assert "selesai" not in step.lower()
    return envelope


def test_every_cli_error_has_actionable_next(cli, samples: Path, tmp_path: Path):
    cases = [
        # exit 2: invalid --pages value
        cli("text", str(samples / "single.pdf"), "--pages", "99", "--format", "json"),
        # exit 2: native argparse error
        cli("text", "--tidak-ada", "--format", "json"),
        # exit 2: missing input file
        cli("text", str(tmp_path / "missing.pdf"), "--format", "json"),
        # exit 3: unsupported format
        cli("text", str(samples / "notes.txt"), "--format", "json"),
        # exit 5: OCR backend unavailable
        cli(
            "ocr",
            str(samples / "scan.pdf"),
            "--format",
            "json",
            env={"DOREADER_OCR_BACKEND": "none"},
        ),
        # exit 5: capability unavailable for DOCX
        cli("pages", str(samples / "sample.docx"), "--format", "json"),
    ]
    for result in cases:
        _assert_actionable_error(result)


def test_emit_error_adds_default_next_when_missing(capsys):
    code = _emit_error("cli", DoreaderError("boom tanpa next"), "json")
    assert code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "error"
    assert payload["next"] == ["doreader doctor"]
    assert payload["error"]["next"] == ["doreader doctor"]


def test_emit_error_keeps_existing_next(capsys):
    code = _emit_error(
        "inspect",
        DoreaderError("rusak", code=3, hint="coba lagi", next=["doreader doctor"]),
        "md",
    )
    assert code == 3
    out = capsys.readouterr().out
    assert "Langkah berikutnya:" in out
    assert "  - doreader doctor" in out


def test_markdown_errors_also_have_next(cli, samples: Path):
    result = cli("text", str(samples / "notes.txt"))
    assert result.code == 3
    assert "Langkah berikutnya:" in result.stdout
    assert "doreader" in result.stdout
