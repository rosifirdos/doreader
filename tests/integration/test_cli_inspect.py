"""Integration tests: ``doreader inspect`` (E1 format detection) via subprocess."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

EXPECTED = {
    "sample.pdf": ("pdf", True),
    "sample.docx": ("docx", True),
    "laporan-ünicode.pdf": ("pdf", True),
    "fake.pdf": ("docx", True),
    "fake.docx": ("pdf", True),
    "no-extension": ("pdf", True),
    "empty.pdf": ("empty", False),
    "notes.txt": ("text", False),
    "page.html": ("html", False),
    "doc.rtf": ("rtf", False),
    "plain.zip": ("zip", False),
    "xlsx-like.xlsx": ("xlsx", False),
    "pptx-like.pptx": ("pptx", False),
    "ooxml-unknown.docx": ("ooxml", False),
    "corrupt.docx": ("corrupt-zip", False),
    "legacy.doc": ("doc", False),
    "legacy.xls": ("xls", False),
    "legacy.ppt": ("ppt", False),
    "encrypted.docx": ("office-encrypted", False),
    "plain.ole": ("ole", False),
    "binary.bin": ("unknown", False),
}


def test_inspect_supported_pdf_json(cli, samples: Path, validate_envelope):
    path = samples / "sample.pdf"
    result = cli("inspect", str(path), "--format", "json")
    assert result.code == 0, result.stderr
    assert result.stderr == ""
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["command"] == "inspect"
    assert envelope["status"] == "ok"
    assert envelope["error"] is None
    assert envelope["warnings"] == []

    source = envelope["source"]
    assert source["path"] == str(path.resolve())
    assert source["format"] == "pdf"
    assert source["size_bytes"] == path.stat().st_size
    assert source["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()

    data = envelope["data"]
    assert data["format"] == "pdf"
    assert data["format_label"] == "PDF"
    assert data["supported"] is True
    assert data["extension"] == ".pdf"
    assert data["extension_ok"] is True
    assert data["path"] == str(path.resolve())
    assert data["sha256"] == source["sha256"]


def test_inspect_supported_docx_json(cli, samples: Path, validate_envelope):
    path = samples / "sample.docx"
    result = cli("inspect", str(path), "--format", "json")
    assert result.code == 0
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["data"]["format"] == "docx"
    assert envelope["source"]["format"] == "docx"
    assert envelope["data"]["format_label"] == "DOCX (Word)"


def test_inspect_relative_path_is_reported_absolute(cli, samples: Path, validate_envelope):
    result = cli("inspect", "sample.pdf", "--format", "json", cwd=samples)
    assert result.code == 0, result.stderr
    envelope = result.json()
    validate_envelope(envelope)
    assert Path(envelope["data"]["path"]).is_absolute()
    assert envelope["data"]["path"] == str((samples / "sample.pdf").resolve())


def test_inspect_markdown_default(cli, samples: Path):
    result = cli("inspect", str(samples / "sample.pdf"))
    assert result.code == 0
    assert result.stderr == ""
    assert "doreader inspect" in result.stdout
    assert "Format   : PDF (pdf) - didukung" in result.stdout
    assert "Ekstensi : .pdf (sesuai)" in result.stdout
    assert "SHA-256" in result.stdout


@pytest.mark.parametrize(
    ("name", "real_format", "expected_extension"),
    [
        ("fake.pdf", "docx", ".pdf"),
        ("fake.docx", "pdf", ".docx"),
    ],
)
def test_inspect_extension_mismatch_warns_but_succeeds(
    cli, samples: Path, validate_envelope, name, real_format, expected_extension
):
    result = cli("inspect", str(samples / name), "--format", "json")
    assert result.code == 0
    envelope = result.json()
    validate_envelope(envelope)
    data = envelope["data"]
    assert data["format"] == real_format
    assert data["extension"] == expected_extension
    assert data["extension_ok"] is False
    assert envelope["warnings"]
    assert "tidak sesuai" in envelope["warnings"][0]


@pytest.mark.parametrize("name", sorted(n for n, (_, ok) in EXPECTED.items() if not ok))
def test_inspect_unsupported_returns_exit_3(cli, samples: Path, validate_envelope, name):
    fmt, _ = EXPECTED[name]
    result = cli("inspect", str(samples / name), "--format", "json")
    assert result.code == 3
    assert "Traceback" not in result.stdout
    assert "Traceback" not in result.stderr
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["command"] == "inspect"
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    assert envelope["error"]["code"] == 3
    assert envelope["error"]["message"]
    assert envelope["error"]["hint"]
    assert envelope["error"]["next"] == ["doreader doctor"]
    assert envelope["error"]["details"]["format"] == fmt
    assert envelope["next"] == ["doreader doctor"]
    assert envelope["source"]["format"] == fmt
    assert envelope["source"]["path"] == str((samples / name).resolve())


def test_inspect_unsupported_markdown_error(cli, samples: Path):
    result = cli("inspect", str(samples / "legacy.doc"))
    assert result.code == 3
    assert "Traceback" not in result.stdout
    assert "Traceback" not in result.stderr
    assert result.stdout.startswith("doreader: ERROR (kode 3)")
    assert "Petunjuk  :" in result.stdout
    assert "Langkah berikutnya:" in result.stdout
    assert "  - doreader doctor" in result.stdout


def test_inspect_missing_file_exit_2(cli, tmp_path: Path, validate_envelope):
    missing = tmp_path / "tidak-ada.pdf"
    result = cli("inspect", str(missing), "--format", "json")
    assert result.code == 2
    assert "Traceback" not in result.stderr
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["status"] == "error"
    assert envelope["error"]["code"] == 2
    assert "tidak ditemukan" in envelope["error"]["message"].lower()
    assert envelope["error"]["hint"]


def test_inspect_directory_exit_2(cli, tmp_path: Path, validate_envelope):
    result = cli("inspect", str(tmp_path), "--format", "json")
    assert result.code == 2
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["error"]["code"] == 2
    assert "folder" in envelope["error"]["message"].lower()


def test_inspect_requires_at_least_one_path(cli, validate_envelope):
    result = cli("inspect", "--format", "json")
    assert result.code == 2
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["command"] == "inspect"
    assert envelope["error"]["code"] == 2
    assert envelope["error"]["hint"]


def test_inspect_multiple_mixed_is_partial_exit_4(cli, samples: Path, validate_envelope):
    args = [
        "inspect",
        str(samples / "sample.pdf"),
        str(samples / "notes.txt"),
        str(samples / "missing.pdf"),
        str(samples / "sample.docx"),
        "--format",
        "json",
    ]
    result = cli(*args)
    assert result.code == 4
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["status"] == "partial"
    assert envelope["error"] is None
    data = envelope["data"]
    assert data["total"] == 4
    assert data["supported"] == 2
    assert data["failed"] == 2
    files = data["files"]
    assert len(files) == 4
    by_name = {Path(item["path"]).name: item for item in files}
    assert by_name["sample.pdf"]["format"] == "pdf"
    assert "error" not in by_name["sample.pdf"]
    assert by_name["sample.docx"]["format"] == "docx"
    assert by_name["notes.txt"]["format"] == "text"
    assert by_name["notes.txt"]["error"]["code"] == 3
    assert by_name["missing.pdf"]["error"]["code"] == 2
    assert len(envelope["warnings"]) >= 2
    assert envelope["next"]


def test_inspect_multiple_all_supported_exit_0(cli, samples: Path, validate_envelope):
    result = cli(
        "inspect",
        str(samples / "sample.pdf"),
        str(samples / "sample.docx"),
        "--format",
        "json",
    )
    assert result.code == 0
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["status"] == "ok"
    assert envelope["data"]["supported"] == 2
    assert envelope["data"]["failed"] == 0


def test_inspect_multiple_all_unsupported_exit_3(cli, samples: Path, validate_envelope):
    result = cli(
        "inspect",
        str(samples / "notes.txt"),
        str(samples / "legacy.doc"),
        "--format",
        "json",
    )
    assert result.code == 3
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["status"] == "error"
    assert envelope["error"]["code"] == 3


def test_inspect_unicode_path_uses_utf8(cli, samples: Path, validate_envelope):
    result = cli(
        "inspect",
        str(samples / "laporan-ünicode.pdf"),
        "--format",
        "json",
        env={"PYTHONIOENCODING": "ascii"},
    )
    assert result.code == 0, result.stderr
    envelope = result.json()
    validate_envelope(envelope)
    assert "ünicode" in envelope["data"]["path"]
    assert "ünicode" in result.stdout

    md = cli("inspect", str(samples / "laporan-ünicode.pdf"), env={"PYTHONIOENCODING": "ascii"})
    assert md.code == 0, md.stderr
    assert "ünicode" in md.stdout


def test_debug_logs_go_to_stderr_only(cli, samples: Path, validate_envelope):
    result = cli(
        "inspect",
        str(samples / "notes.txt"),
        "--format",
        "json",
        env={"DOREADER_LOG": "DEBUG"},
    )
    assert result.code == 3
    envelope = result.json()  # stdout remains pure JSON
    validate_envelope(envelope)
    assert "doreader: DEBUG" in result.stderr
    assert "DEBUG" not in result.stdout
    assert "Traceback" not in result.stderr


def test_inspect_invalid_arguments_exit_2(cli, samples: Path, validate_envelope):
    result = cli(
        "inspect",
        str(samples / "sample.pdf"),
        "--format",
        "json",
        "--tidak-ada",
    )
    assert result.code == 2
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["command"] == "inspect"
    assert envelope["status"] == "error"
    assert envelope["error"]["code"] == 2

    bad_format = cli("inspect", str(samples / "sample.pdf"), "--format", "xml")
    assert bad_format.code == 2
    assert "Traceback" not in bad_format.stderr
    assert bad_format.stdout.startswith("doreader: ERROR (kode 2)")


def test_unknown_command_returns_structured_error(cli, validate_envelope):
    result = cli("tidak-dikenal", "--format", "json")
    assert result.code == 2
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["command"] == "cli"
    assert envelope["status"] == "error"
    assert envelope["error"]["code"] == 2
    assert "Traceback" not in result.stderr

    md = cli("tidak-dikenal")
    assert md.code == 2
    assert md.stdout.startswith("doreader: ERROR (kode 2)")
    assert "Traceback" not in md.stderr


def test_inspect_output_is_deterministic(cli, samples: Path):
    first = cli("inspect", str(samples / "sample.pdf"), "--format", "json")
    second = cli("inspect", str(samples / "sample.pdf"), "--format", "json")
    assert first.code == second.code == 0
    assert json.loads(first.stdout) == json.loads(second.stdout)
