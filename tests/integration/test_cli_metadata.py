"""Integration tests: ``doreader metadata`` for PDF (FR-16)."""

from __future__ import annotations

from pathlib import Path

from conftest import run_cli

PASSWORD = "sandi-salah-sekali-999"


def test_metadata_rich_pdf_json(cli, samples: Path, validate_envelope):
    result = cli("metadata", str(samples / "rich.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    assert result.stderr == ""
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "metadata"
    assert envelope["status"] == "ok"
    assert envelope["error"] is None
    assert envelope["warnings"] == []
    assert envelope["next"] == []
    assert envelope["source"]["format"] == "pdf"
    assert envelope["source"]["path"] == str((samples / "rich.pdf").resolve())

    data = envelope["data"]
    assert data["format"] == "pdf"
    assert data["pdf_version"] == "1.7"
    assert data["pages"] == 4
    assert data["encrypted"] is False
    assert data["title"] == "Laporan Tahunan 2026"
    assert data["author"] == "Tim Riset"
    assert data["subject"] == "Ringkasan Keuangan"
    assert data["keywords"] == "laporan, keuangan, 2026"
    assert data["creator"] == "doreader-fixture"
    assert data["producer"] == "PyMuPDF"
    assert data["creation_date"] == "D:20260115103000+07'00'"
    assert data["mod_date"] == "D:20260220120000Z"
    assert data["created"] == "2026-01-15T10:30:00+07:00"
    assert data["modified"] == "2026-02-20T12:00:00+00:00"

    page_size = data["page_size"]
    assert page_size["label"] == "A4"
    assert page_size["orientation"] == "portrait"
    assert page_size["width_pt"] == 595.0
    assert page_size["height_pt"] == 842.0
    assert page_size["width_mm"] == 209.9
    assert page_size["height_mm"] == 297.0
    assert len(data["page_sizes"]) == 1
    assert data["page_sizes"][0]["count"] == 4
    assert data["page_sizes"][0]["label"] == "A4"

    assert isinstance(data["xmp"], str)
    assert "Laporan Tahunan 2026 XMP" in data["xmp"]
    assert data["xmp_fields"]["title"] == "Laporan Tahunan 2026 XMP"
    assert data["xmp_fields"]["author"] == "Tim Riset XMP"
    assert data["xmp_fields"]["creator_tool"] == "doreader-fixture-xmp"


def test_metadata_minimal_pdf_has_null_fields_and_no_xmp(cli, samples: Path, validate_envelope):
    result = cli("metadata", str(samples / "sample.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["format"] == "pdf"
    assert data["pages"] == 2
    assert data["encrypted"] is False
    assert data["pdf_version"]
    assert data["title"] is None
    assert data["author"] is None
    assert data["subject"] is None
    assert data["keywords"] is None
    assert data["creator"] is None
    assert data["producer"] is None
    assert data["created"] is None
    assert data["modified"] is None
    assert data["xmp"] is None
    assert data["xmp_fields"] == {}
    assert data["page_size"]["label"] == "A4"
    assert data["page_sizes"][0]["count"] == 2
    assert envelope["warnings"] == []


def test_metadata_markdown(cli, samples: Path):
    result = cli("metadata", str(samples / "rich.pdf"))
    assert result.code == 0
    assert result.stderr == ""
    assert result.stdout.startswith("doreader metadata\n")
    assert "Format        : PDF (1.7)" in result.stdout
    assert "Halaman       : 4" in result.stdout
    assert "Terenkripsi   : tidak" in result.stdout
    assert "A4" in result.stdout
    assert "Judul         : Laporan Tahunan 2026" in result.stdout
    assert "Penulis       : Tim Riset" in result.stdout
    assert "XMP           : ada (" in result.stdout

    minimal = cli("metadata", str(samples / "sample.pdf"))
    assert minimal.code == 0
    assert "Judul         : -" in minimal.stdout
    assert "XMP           : tidak ada" in minimal.stdout


def test_metadata_light_corrupt_warns_and_succeeds(cli, samples: Path, validate_envelope):
    result = cli("metadata", str(samples / "light-corrupt.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert any("dipulihkan otomatis" in warning for warning in envelope["warnings"])
    assert envelope["data"]["pages"] == 3
    markdown = cli("metadata", str(samples / "light-corrupt.pdf"))
    assert markdown.code == 0
    assert "Peringatan:" in markdown.stdout
    assert "dipulihkan otomatis" in markdown.stdout


def test_metadata_corrupt_pdf_returns_exit_3(cli, samples: Path, validate_envelope):
    result = cli("metadata", str(samples / "corrupt.pdf"), "--format", "json")
    assert result.code == 3
    assert "Traceback" not in result.stdout
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "metadata"
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    assert envelope["error"]["code"] == 3
    assert "rusak" in envelope["error"]["message"].lower()
    assert envelope["error"]["hint"]


def test_metadata_encrypted_pdf_with_correct_password(cli, samples: Path, validate_envelope):
    result = cli(
        "metadata",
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
    assert data["encrypted"] is True
    assert data["title"] == "Dokumen Rahasia"
    assert data["author"] == "Tim Keamanan"
    assert data["pdf_version"]
    assert data["pages"] == 2


def test_metadata_encrypted_wrong_password_is_structured_error(
    cli, samples: Path, validate_envelope
):
    result = cli(
        "metadata",
        str(samples / "encrypted.pdf"),
        "--password",
        PASSWORD,
        "--format",
        "json",
    )
    assert result.code == 3
    envelope = validate_envelope(result.json())
    assert envelope["error"]["code"] == 3
    assert "salah" in envelope["error"]["message"].lower()
    assert PASSWORD not in result.stdout
    assert PASSWORD not in result.stderr


def test_metadata_output_is_deterministic(cli, samples: Path):
    first = cli("metadata", str(samples / "rich.pdf"), "--format", "json")
    second = cli("metadata", str(samples / "rich.pdf"), "--format", "json")
    assert first.code == second.code == 0
    assert first.stdout == second.stdout


def test_metadata_direct_runner_is_reused_by_cli(cli, samples: Path):
    # Sanity check: direct CLI entry via run_cli matches the fixture invocation.
    result = run_cli("metadata", str(samples / "rich.pdf"), "--format", "json")
    assert result.code == 0
    assert result.json()["data"]["title"] == "Laporan Tahunan 2026"
