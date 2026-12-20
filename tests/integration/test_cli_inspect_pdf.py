"""Integration tests: enriched PDF ``doreader inspect`` (E2, FR-10, FR-13, FR-14, FR-30)."""

from __future__ import annotations

import json
import time
from pathlib import Path

PASSWORD = "sandi-salah-sekali-999"


def test_inspect_pdf_sample_has_text_layer_and_metadata_summary(
    cli, samples: Path, validate_envelope
):
    path = samples / "sample.pdf"
    result = cli("inspect", str(path), "--format", "json")
    assert result.code == 0, result.stderr
    assert result.stderr == ""
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    assert envelope["warnings"] == []
    data = envelope["data"]
    assert data["format"] == "pdf"
    assert data["pages"] == 2
    assert data["encrypted"] is False
    assert data["locked"] is False
    assert data["repaired"] is False
    assert data["pdf_version"]
    assert data["text_layer"] == "full"
    assert data["pages_without_text"] == []
    assert data["pages_partial_text"] == []
    assert len(data["text_layer_pages"]) == 2
    for number, info in enumerate(data["text_layer_pages"], start=1):
        assert info["page"] == number
        assert info["text_layer"] == "full"
        assert info["chars"] > 0
    assert data["has_outline"] is False
    assert data["outline_count"] == 0
    assert data["garbled"] is False
    assert data["recommended"] == "read"
    assert set(data["metadata"]) == {
        "title",
        "author",
        "subject",
        "keywords",
        "creator",
        "producer",
        "created",
        "modified",
    }
    assert any("doreader read" in step for step in envelope["next"])
    assert any("doreader text" in step for step in envelope["next"])

    markdown = cli("inspect", str(path))
    assert markdown.code == 0
    assert "Halaman  : 2" in markdown.stdout
    assert "PDF" in markdown.stdout
    assert "Text layer: full" in markdown.stdout


def test_inspect_pdf_mixed_detects_pages_without_text_and_recommends_ocr(
    cli, samples: Path, validate_envelope
):
    result = cli("inspect", str(samples / "mixed.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    data = envelope["data"]
    assert data["pages"] == 3
    assert data["text_layer"] == "partial"
    assert data["pages_without_text"] == [2]
    assert data["pages_partial_text"] == [3]
    assert data["recommended"] == "ocr"
    warnings = envelope["warnings"]
    assert any(
        "Halaman 2 tidak memiliki lapisan teks; gunakan --ocr auto." in warning
        for warning in warnings
    )
    assert any("Halaman 3" in warning and "sebagian" in warning for warning in warnings)
    assert len(envelope["next"]) == 1
    assert envelope["next"][0].startswith(f'doreader read "{samples / "mixed.pdf"}" --out ')
    assert "--ocr auto --lang id+en" in envelope["next"][0]


def test_inspect_pdf_rich_reports_outline_metadata_and_next_outline(
    cli, samples: Path, validate_envelope
):
    result = cli("inspect", str(samples / "rich.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["pages"] == 4
    assert data["has_outline"] is True
    assert data["outline_count"] == 5
    assert data["metadata"]["title"] == "Laporan Tahunan 2026"
    assert data["metadata"]["author"] == "Tim Riset"
    assert data["metadata"]["created"] == "2026-01-15T10:30:00+07:00"
    assert data["metadata"]["modified"] == "2026-02-20T12:00:00+00:00"
    assert data["recommended"] == "read"
    assert data["garbled"] is False
    assert any("doreader outline" in step for step in envelope["next"])


def test_inspect_pdf_garbled_warns_and_recommends_ocr(cli, samples: Path, validate_envelope):
    result = cli("inspect", str(samples / "garbled.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["garbled"] is True
    assert data["recommended"] == "ocr"
    joined = " ".join(envelope["warnings"]).lower()
    assert "garbled" in joined
    assert "ocr" in joined
    assert "--ocr auto" in envelope["next"][0]


def test_inspect_pdf_light_corrupt_repaired_with_warning(cli, samples: Path, validate_envelope):
    result = cli("inspect", str(samples / "light-corrupt.pdf"), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    data = envelope["data"]
    assert data["repaired"] is True
    assert data["pages"] == 3
    assert data["text_layer"] == "full"
    assert any("dipulihkan otomatis" in warning for warning in envelope["warnings"])


def test_inspect_pdf_total_corrupt_returns_exit_3(cli, samples: Path, validate_envelope):
    result = cli("inspect", str(samples / "corrupt.pdf"), "--format", "json")
    assert result.code == 3
    assert "Traceback" not in result.stdout
    assert "Traceback" not in result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "inspect"
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    assert envelope["error"]["code"] == 3
    assert "rusak" in envelope["error"]["message"].lower()
    assert envelope["error"]["hint"]


def test_inspect_pdf_encrypted_without_password_reports_locked(
    cli, samples: Path, validate_envelope
):
    path = samples / "encrypted.pdf"
    result = cli("inspect", str(path), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    data = envelope["data"]
    assert data["format"] == "pdf"
    assert data["encrypted"] is True
    assert data["locked"] is True
    assert data["pages"] == 2
    assert data["text_layer"] is None
    assert data["pages_without_text"] == []
    assert data["has_outline"] is None
    assert data["recommended"] == "password"
    assert any("password" in warning.lower() for warning in envelope["warnings"])
    assert envelope["next"] == [
        f'doreader inspect "{path}" --password <PASSWORD> --format json'
    ]
    assert "rahasia" not in result.stdout
    assert "rahasia" not in result.stderr


def test_inspect_pdf_encrypted_with_correct_password(cli, samples: Path, validate_envelope):
    path = samples / "encrypted.pdf"
    result = cli(
        "inspect", str(path), "--password", "rahasia", "--format", "json"
    )
    assert result.code == 0, result.stderr
    assert "rahasia" not in result.stdout
    assert "rahasia" not in result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    data = envelope["data"]
    assert data["encrypted"] is True
    assert data["locked"] is False
    assert data["pages"] == 2
    assert data["text_layer"] == "full"
    assert data["pages_without_text"] == []
    assert data["has_outline"] is True
    assert data["outline_count"] == 2
    assert data["metadata"]["title"] == "Dokumen Rahasia"
    assert data["metadata"]["author"] == "Tim Keamanan"
    assert data["recommended"] == "read"
    assert envelope["warnings"] == []


def test_inspect_pdf_encrypted_with_wrong_password_returns_exit_3_and_hides_password(
    cli, samples: Path, validate_envelope
):
    result = cli(
        "inspect",
        str(samples / "encrypted.pdf"),
        "--password",
        PASSWORD,
        "--format",
        "json",
        env={"DOREADER_LOG": "DEBUG"},
    )
    assert result.code == 3
    assert "Traceback" not in result.stdout
    assert "Traceback" not in result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    assert envelope["error"]["code"] == 3
    assert "password pdf salah" in envelope["error"]["message"].lower()
    assert envelope["error"]["hint"]
    assert any("--password" in step for step in envelope["error"]["next"])
    assert PASSWORD not in result.stdout
    assert PASSWORD not in result.stderr


def test_inspect_docx_does_not_include_pdf_fields(cli, samples: Path, validate_envelope):
    result = cli("inspect", str(samples / "sample.docx"), "--format", "json")
    assert result.code == 0, result.stderr
    data = validate_envelope(result.json())["data"]
    assert data["format"] == "docx"
    assert "text_layer" not in data
    assert "pages_without_text" not in data


def test_inspect_pdf_output_is_deterministic_for_rich_pdf(cli, samples: Path):
    first = cli("inspect", str(samples / "rich.pdf"), "--format", "json")
    second = cli("inspect", str(samples / "rich.pdf"), "--format", "json")
    assert first.code == second.code == 0
    assert json.loads(first.stdout) == json.loads(second.stdout)


def test_inspect_100_page_pdf_is_fast(cli, samples: Path, validate_envelope):
    # Import outside the timed section so only document work is measured.
    from doreader.detect import detect_file
    from doreader.pdf.common import require_pymupdf
    from doreader.pdf.inspect import inspect_pdf

    require_pymupdf()
    big = samples / "big.pdf"

    started = time.perf_counter()
    detection = detect_file(str(big))
    inspection = inspect_pdf(detection)
    elapsed = time.perf_counter() - started
    assert elapsed < 1.0, f"inspect_pdf 100 halaman butuh {elapsed:.3f} dtk"
    assert inspection.fields["pages"] == 100
    assert len(inspection.fields["text_layer_pages"]) == 100
    assert inspection.fields["text_layer"] == "full"

    # End-to-end CLI path stays functional and reasonably quick.
    result = cli("inspect", str(big), "--format", "json")
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["data"]["pages"] == 100
    assert envelope["data"]["text_layer"] == "full"
    assert len(envelope["warnings"]) == 0
