"""Integration tests: command registry, usage errors, and clean stdout/stderr separation."""

from __future__ import annotations

import pytest
from conftest import run_cli
from doreader.cli import _HANDLERS, build_parser
from doreader.result import COMMAND_NAMES


def test_every_registered_command_has_a_handler():
    parser = build_parser()
    subparsers_action = next(
        action
        for action in parser._actions
        if getattr(action, "dest", None) == "command" and hasattr(action, "choices")
    )
    assert set(subparsers_action.choices) == set(COMMAND_NAMES)
    assert set(COMMAND_NAMES) <= set(_HANDLERS)
    assert "batch" in _HANDLERS


@pytest.mark.parametrize("command", COMMAND_NAMES)
def test_every_command_help_lists_format(cli, command):
    result = cli(command, "--help")
    assert result.code == 0
    assert "--format" in result.stdout
    assert "md" in result.stdout and "json" in result.stdout


def test_batch_missing_input_is_usage_error_exit_2(cli, validate_envelope):
    # Missing required INPUT -> exit 2 (structured usage error), not a crash.
    result = cli("batch", "--format", "json")
    assert result.code == 2
    assert "Traceback" not in result.stdout
    assert "Traceback" not in result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "batch"
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    assert envelope["error"]["code"] == 2
    assert envelope["error"]["hint"]
    assert envelope["error"]["next"]


def test_cli_error_keeps_stdout_json_only_and_logs_to_stderr(
    cli, validate_envelope
):
    result = cli("batch", "--format", "json", env={"DOREADER_LOG": "DEBUG"})
    assert result.code == 2
    # stdout is strictly the JSON envelope; debug logs only appear on stderr.
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "error"
    assert "doreader: DEBUG" not in result.stdout
    assert "doreader: DEBUG" in result.stderr


def test_run_cli_directly_from_conftest_import():
    # conftest.run_cli is the same helper used by fixtures.
    result = run_cli("doctor", "--format", "json")
    assert result.code == 0
