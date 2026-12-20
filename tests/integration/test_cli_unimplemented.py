"""Integration tests: registered-but-unimplemented commands fail cleanly."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import run_cli
from doreader.result import COMMAND_NAMES

# E4: all PDF commands (including ocr) are implemented; only batch (E7) remains.
IMPLEMENTED = {
    "doctor",
    "inspect",
    "read",
    "text",
    "tables",
    "metadata",
    "outline",
    "images",
    "pages",
    "ocr",
}
UNIMPLEMENTED = [name for name in COMMAND_NAMES if name not in IMPLEMENTED]


@pytest.mark.parametrize("command", UNIMPLEMENTED)
def test_unimplemented_command_json_is_structured_exit_5(
    cli, samples: Path, validate_envelope, command
):
    result = cli(command, str(samples / "sample.pdf"), "--format", "json")
    assert result.code == 5
    assert "Traceback" not in result.stdout
    assert "Traceback" not in result.stderr
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["command"] == command
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    assert envelope["source"] is None
    assert envelope["error"]["code"] == 5
    assert command in envelope["error"]["message"]
    assert "belum diimplementasikan" in envelope["error"]["message"]
    assert envelope["error"]["hint"]
    assert envelope["error"]["next"]
    assert envelope["next"] == envelope["error"]["next"]
    assert "doreader doctor" in envelope["next"]


@pytest.mark.parametrize("command", UNIMPLEMENTED)
def test_unimplemented_command_markdown_is_structured_exit_5(cli, samples: Path, command):
    result = cli(command, str(samples / "sample.pdf"))
    assert result.code == 5
    assert "Traceback" not in result.stdout
    assert "Traceback" not in result.stderr
    assert result.stdout.startswith("doreader: ERROR (kode 5)")
    assert "Pesan     :" in result.stdout
    assert "Petunjuk  :" in result.stdout
    assert "Langkah berikutnya:" in result.stdout
    assert "  - doreader doctor" in result.stdout


def test_unimplemented_command_does_not_touch_stdout_with_logs(
    cli, samples: Path, validate_envelope
):
    result = cli(
        "batch",
        str(samples / "sample.pdf"),
        "--format",
        "json",
        env={"DOREADER_LOG": "DEBUG"},
    )
    assert result.code == 5
    envelope = result.json()
    validate_envelope(envelope)
    assert "doreader: DEBUG" in result.stderr


def test_unimplemented_command_still_validates_cli_arguments(cli, validate_envelope):
    # Missing required INPUT -> exit 2 (usage), not exit 5.
    result = cli("batch", "--format", "json")
    assert result.code == 2
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["command"] == "batch"
    assert envelope["error"]["code"] == 2


@pytest.mark.parametrize("command", UNIMPLEMENTED)
def test_unimplemented_command_help_lists_format(cli, command):
    result = cli(command, "--help")
    assert result.code == 0
    assert "--format" in result.stdout
    assert "md" in result.stdout and "json" in result.stdout


def test_run_cli_directly_from_conftest_import():
    # conftest.run_cli is the same helper used by fixtures.
    result = run_cli("doctor", "--format", "json")
    assert result.code == 0
