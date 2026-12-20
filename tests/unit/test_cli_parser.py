"""Unit tests for the CLI dispatcher/parser (cli.py)."""

from __future__ import annotations

import pytest
from doreader.cli import (
    _peek_command,
    _peek_format,
    build_parser,
)
from doreader.result import COMMAND_NAMES, UsageError
from doreader.util.text import DEFAULT_MAX_CHARS

MINIMAL_ARGS: dict[str, list[str]] = {
    "doctor": [],
    "inspect": ["file.pdf"],
    "read": ["file.pdf"],
    "text": ["file.pdf"],
    "tables": ["file.pdf"],
    "metadata": ["file.pdf"],
    "outline": ["file.pdf"],
    "images": ["file.pdf"],
    "pages": ["file.pdf"],
    "ocr": ["file.pdf"],
    "batch": ["file.pdf"],
}


def test_every_command_is_registered():
    parser = build_parser()
    help_text = parser.format_help()
    for command in COMMAND_NAMES:
        assert command in help_text
        args = parser.parse_args([command, *MINIMAL_ARGS[command]])
        assert args.command == command
    assert set(MINIMAL_ARGS) == set(COMMAND_NAMES)


@pytest.mark.parametrize("command", COMMAND_NAMES)
def test_every_command_supports_format_md_json_default_md(command):
    parser = build_parser()
    default = parser.parse_args([command, *MINIMAL_ARGS[command]])
    assert default.format == "md"
    as_json = parser.parse_args([command, *MINIMAL_ARGS[command], "--format", "json"])
    assert as_json.format == "json"
    as_md = parser.parse_args([command, *MINIMAL_ARGS[command], "--format", "md"])
    assert as_md.format == "md"


def test_tables_accepts_csv_format_only_extra():
    parser = build_parser()
    args = parser.parse_args(["tables", "file.pdf", "--format", "csv"])
    assert args.format == "csv"
    with pytest.raises(UsageError):
        parser.parse_args(["tables", "file.pdf", "--format", "xml"])


def test_read_defaults_follow_prd():
    args = build_parser().parse_args(["read", "a.pdf"])
    assert args.out is None
    assert args.pages is None
    assert args.ocr == "auto"
    assert args.lang == "id+en"
    assert args.tables is True
    assert args.images is False
    assert args.max_chars == DEFAULT_MAX_CHARS == 40_000
    assert args.password is None


def test_read_flags():
    args = build_parser().parse_args(
        [
            "read",
            "a.pdf",
            "--out",
            "o",
            "--pages",
            "1,3-5",
            "--ocr",
            "force",
            "--lang",
            "en",
            "--no-tables",
            "--images",
            "--max-chars",
            "1234",
            "--password",
            "rahasia",
        ]
    )
    assert args.out == "o"
    assert args.pages == "1,3-5"
    assert args.ocr == "force"
    assert args.lang == "en"
    assert args.tables is False
    assert args.images is True
    assert args.max_chars == 1234
    assert args.password == "rahasia"
    with pytest.raises(UsageError):
        build_parser().parse_args(["read", "a.pdf", "--ocr", "kadang"])


def test_text_defaults_and_flags():
    parser = build_parser()
    args = parser.parse_args(["text", "a.pdf"])
    assert args.mode == "layout"
    assert args.max_chars == DEFAULT_MAX_CHARS
    assert args.pages is None
    assert args.password is None
    custom = parser.parse_args(
        ["text", "a.pdf", "--mode", "plain", "--pages", "2", "--max-chars", "50", "--password", "p"]
    )
    assert custom.mode == "plain"
    assert custom.pages == "2"
    assert custom.max_chars == 50
    with pytest.raises(UsageError):
        parser.parse_args(["text", "a.pdf", "--mode", "aneh"])


def test_pages_defaults():
    args = build_parser().parse_args(["pages", "a.pdf", "--pages", "3,5-7"])
    assert args.dpi == 150
    assert args.pages == "3,5-7"
    assert args.out is None
    assert args.password is None
    custom = build_parser().parse_args(
        ["pages", "a.pdf", "--dpi", "300", "--out", "o", "--password", "p"]
    )
    assert custom.dpi == 300
    assert custom.out == "o"
    assert custom.password == "p"


def test_tables_and_images_accept_pages_and_password():
    parser = build_parser()
    tables = parser.parse_args(
        ["tables", "a.pdf", "--pages", "1-2", "--out", "o", "--password", "p", "--format", "csv"]
    )
    assert tables.pages == "1-2"
    assert tables.out == "o"
    assert tables.password == "p"
    assert tables.format == "csv"
    images = parser.parse_args(
        ["images", "a.pdf", "--pages", "2", "--out", "o", "--password", "p", "--lang", "en"]
    )
    assert images.pages == "2"
    assert images.out == "o"
    assert images.password == "p"
    assert images.lang == "en"
    assert images.ocr_images is False


def test_batch_defaults_and_flags():
    parser = build_parser()
    args = parser.parse_args(["batch", "a.pdf", "docs"])
    assert args.inputs == ["a.pdf", "docs"]
    assert args.tasks == "text,tables,metadata"
    assert args.jobs == 1
    assert args.resume is False
    assert args.recursive is False
    assert args.continue_on_error is True
    assert args.fail_fast is False

    custom = parser.parse_args(
        [
            "batch",
            "docs",
            "--out",
            "o",
            "--tasks",
            "text",
            "--jobs",
            "4",
            "--resume",
            "--recursive",
            "--no-continue-on-error",
            "--fail-fast",
        ]
    )
    assert custom.tasks == "text"
    assert custom.jobs == 4
    assert custom.resume is True
    assert custom.recursive is True
    assert custom.continue_on_error is False
    assert custom.fail_fast is True


def test_ocr_and_images_flags():
    parser = build_parser()
    ocr = parser.parse_args(["ocr", "a.pdf", "--force", "--lang", "id", "--pages", "1"])
    assert ocr.force is True
    assert ocr.lang == "id"
    assert ocr.pages == "1"
    images = parser.parse_args(["images", "a.pdf", "--ocr-images", "--out", "o"])
    assert images.ocr_images is True
    assert images.out == "o"


def test_parse_errors_raise_structured_usage_error():
    parser = build_parser()
    with pytest.raises(UsageError) as info:
        parser.parse_args(["tidak-dikenal"])
    assert info.value.code == 2
    assert info.value.hint
    with pytest.raises(UsageError):
        parser.parse_args(["inspect"])  # butuh minimal satu path
    with pytest.raises(UsageError):
        parser.parse_args(["read", "a.pdf", "--max-chars", "bukan-angka"])
    with pytest.raises(UsageError):
        parser.parse_args(["read", "a.pdf", "--format", "xml"])


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        ([], "md"),
        (["doctor"], "md"),
        (["doctor", "--format", "json"], "json"),
        (["doctor", "--format=json"], "json"),
        (["inspect", "a.pdf", "--format", "md"], "md"),
        (["tables", "a.pdf", "--format", "csv"], "md"),
        (["--format", "json", "doctor"], "json"),
    ],
)
def test_peek_format(argv, expected):
    assert _peek_format(argv) == expected


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        ([], "cli"),
        (["doctor"], "doctor"),
        (["--version"], "cli"),
        (["--format", "json", "doctor"], "doctor"),
        (["tidak-dikenal"], "cli"),
        (["inspect", "a.pdf"], "inspect"),
    ],
)
def test_peek_command(argv, expected):
    assert _peek_command(argv) == expected
