"""Integration tests: ``doreader outline`` for PDF (FR-17)."""

from __future__ import annotations

from pathlib import Path

from conftest import run_cli

EXPECTED_OUTLINE = [
    {"level": 1, "title": "Bab 1 Pendahuluan", "page": 1},
    {"level": 2, "title": "1.1 Latar Belakang", "page": 1},
    {"level": 1, "title": "Bab 2 Metode", "page": 2},
    {"level": 2, "title": "2.1 Data", "page": 3},
    {"level": 1, "title": "Lampiran", "page": 4},
]


def test_outline_rich_pdf_json(cli, samples: Path, validate_envelope):
    result = cli("outline", str(samples / "rich.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    assert result.stderr == ""
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "outline"
    assert envelope["status"] == "ok"
    assert envelope["error"] is None
    assert envelope["warnings"] == []
    assert envelope["next"] == []
    assert envelope["source"]["format"] == "pdf"
    assert envelope["source"]["path"] == str((samples / "rich.pdf").resolve())

    data = envelope["data"]
    assert data["format"] == "pdf"
    assert data["pages"] == 4
    assert data["has_outline"] is True
    assert data["count"] == 5
    assert data["outline"] == EXPECTED_OUTLINE


def test_outline_pdf_without_bookmarks_is_ok_with_suggestion(cli, samples: Path, validate_envelope):
    result = cli("outline", str(samples / "sample.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert envelope["error"] is None
    data = envelope["data"]
    assert data["has_outline"] is False
    assert data["count"] == 0
    assert data["outline"] == []
    assert data["pages"] == 2
    assert envelope["warnings"] == []
    assert envelope["next"]
    assert "doreader text" in envelope["next"][0]


def test_outline_markdown_nested_indentation(cli, samples: Path):
    result = cli("outline", str(samples / "rich.pdf"))
    assert result.code == 0
    assert result.stderr == ""
    lines = result.stdout.splitlines()
    assert lines[0].startswith("doreader outline")
    assert "- [hal. 1] Bab 1 Pendahuluan" in lines
    assert "  - [hal. 1] 1.1 Latar Belakang" in lines
    assert "  - [hal. 3] 2.1 Data" in lines
    assert "- [hal. 4] Lampiran" in lines

    empty = cli("outline", str(samples / "sample.pdf"))
    assert empty.code == 0
    assert "Tidak ada bookmark/outline" in empty.stdout
    assert "Langkah berikutnya:" in empty.stdout
    assert "doreader text" in empty.stdout


def test_outline_light_corrupt_warns(cli, samples: Path, validate_envelope):
    result = cli("outline", str(samples / "light-corrupt.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert any("dipulihkan otomatis" in warning for warning in envelope["warnings"])
    assert envelope["data"]["has_outline"] is False


def test_outline_corrupt_pdf_returns_exit_3(cli, samples: Path, validate_envelope):
    result = cli("outline", str(samples / "corrupt.pdf"), "--format", "json")
    assert result.code == 3
    assert "Traceback" not in result.stdout
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "outline"
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    assert envelope["error"]["code"] == 3
    assert envelope["error"]["hint"]


def test_outline_encrypted_pdf_with_correct_password(cli, samples: Path, validate_envelope):
    result = cli(
        "outline",
        str(samples / "encrypted.pdf"),
        "--password",
        "rahasia",
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert envelope["warnings"] == []
    data = envelope["data"]
    assert data["has_outline"] is True
    assert data["count"] == 2
    assert data["outline"] == [
        {"level": 1, "title": "Bab Rahasia", "page": 1},
        {"level": 1, "title": "Lampiran Rahasia", "page": 2},
    ]


def test_outline_encrypted_pdf_wrong_password_exit_3(cli, samples: Path, validate_envelope):
    result = cli(
        "outline",
        str(samples / "encrypted.pdf"),
        "--password",
        "bukan-password",
        "--format",
        "json",
    )
    assert result.code == 3
    envelope = validate_envelope(result.json())
    assert envelope["error"]["code"] == 3
    assert "bukan-password" not in result.stdout
    assert "bukan-password" not in result.stderr


def test_outline_output_is_deterministic(cli, samples: Path):
    first = cli("outline", str(samples / "rich.pdf"), "--format", "json")
    second = cli("outline", str(samples / "rich.pdf"), "--format", "json")
    assert first.code == second.code == 0
    assert first.stdout == second.stdout


def test_outline_direct_runner_is_reused_by_cli(cli, samples: Path):
    result = run_cli("outline", str(samples / "rich.pdf"), "--format", "json")
    assert result.code == 0
    assert result.json()["data"]["count"] == 5
