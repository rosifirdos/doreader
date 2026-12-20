"""Integration tests: ``doreader ocr`` and ``read --ocr`` (E4 scan & OCR)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from generate_fixtures import HYBRID_SCAN_LINES, SCAN_PAGE_LINES

INSTALL_HINT = "pip install -r requirements-ocr.txt"


def _backend_available() -> bool:
    if os.environ.get("DOREADER_OCR_BACKEND", "").strip().lower() in {
        "none",
        "off",
        "disabled",
        "0",
    }:
        return False
    from doreader.ocr import select_backend

    try:
        return select_backend() is not None
    except Exception:
        return False


requires_ocr = pytest.mark.skipif(
    not _backend_available(),
    reason="Backend OCR (rapidocr-onnxruntime/pytesseract) tidak terpasang",
)


def _flat(text: str) -> str:
    return " ".join(text.split())


def _cer(expected: str, actual: str) -> float:
    expected = _flat(expected)
    actual = _flat(actual)
    if not expected:
        return 0.0 if not actual else 1.0
    previous = list(range(len(actual) + 1))
    for i, expected_char in enumerate(expected, 1):
        current = [i]
        for j, actual_char in enumerate(actual, 1):
            current.append(
                min(
                    previous[j] + 1,
                    current[j - 1] + 1,
                    previous[j - 1] + (expected_char != actual_char),
                )
            )
        previous = current
    return previous[-1] / len(expected)


def _payload(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_ocr_missing_backend_exit_5_with_install_hint(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "ocr-no-backend"
    result = cli(
        "ocr",
        str(samples / "scan.pdf"),
        "--out",
        str(out),
        "--format",
        "json",
        env={"DOREADER_OCR_BACKEND": "none"},
    )
    assert result.code == 5, result.stderr
    assert "Traceback" not in result.stdout
    envelope = validate_envelope(result.json())
    assert envelope["command"] == "ocr"
    assert envelope["status"] == "error"
    assert envelope["data"] is None
    error = envelope["error"]
    assert error["code"] == 5
    assert INSTALL_HINT in error["hint"]
    assert "doreader doctor" in error["hint"]
    assert INSTALL_HINT in error["next"]
    assert INSTALL_HINT in envelope["next"]
    details = error["details"]
    assert details["env_override"] == {"DOREADER_OCR_BACKEND": "none"}
    backends = {entry["name"]: entry for entry in details["backends"]}
    assert set(backends) == {"rapidocr", "tesseract"}
    assert not out.exists()


def test_ocr_validates_arguments_before_backend(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    bad_dpi = cli(
        "ocr",
        str(samples / "scan.pdf"),
        "--dpi",
        "10",
        "--out",
        str(tmp_path / "bad-dpi"),
        "--format",
        "json",
        env={"DOREADER_OCR_BACKEND": "none"},
    )
    assert bad_dpi.code == 2
    envelope = validate_envelope(bad_dpi.json())
    assert envelope["error"]["code"] == 2
    assert "--dpi" in envelope["error"]["message"]

    bad_lang = cli(
        "ocr",
        str(samples / "scan.pdf"),
        "--lang",
        "id++en",
        "--out",
        str(tmp_path / "bad-lang"),
        "--format",
        "json",
        env={"DOREADER_OCR_BACKEND": "none"},
    )
    assert bad_lang.code == 2
    envelope = validate_envelope(bad_lang.json())
    assert envelope["error"]["code"] == 2
    assert "--lang" in envelope["error"]["message"]


@requires_ocr
def test_ocr_scan_accuracy_cache_and_force(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    out = tmp_path / "scan-out"
    first = cli(
        "ocr",
        str(samples / "scan.pdf"),
        "--out",
        str(out),
        "--format",
        "json",
    )
    assert first.code == 0, first.stderr
    assert first.stderr == ""
    envelope = validate_envelope(first.json())
    assert envelope["status"] == "ok"
    data = envelope["data"]
    assert data["format"] == "pdf"
    assert data["backend"] in {"rapidocr", "tesseract"}
    assert isinstance(data["languages"], list) and data["languages"]
    assert data["lang"] == "id+en"
    assert data["dpi"] == 300
    assert data["pages_total"] == 3
    assert data["pages"] == [1, 2, 3]
    assert data["count"] == 3
    assert data["confidence_avg"] is not None and data["confidence_avg"] > 0.6
    assert data["cached_pages"] == 0
    assert data["computed_pages"] == 3
    assert data["out_dir"] == str(out.resolve())
    ocr_json = Path(data["ocr_json"])
    assert ocr_json == (out / "ocr.json").resolve()
    assert ocr_json.is_file()

    payload = _payload(ocr_json)
    assert payload["schema_version"] == "1.0"
    assert payload["command"] == "ocr"
    assert payload["source"]["path"] == str((samples / "scan.pdf").resolve())
    assert payload["backend"] == data["backend"]
    assert payload["languages"] == data["languages"]
    assert payload["lang"] == "id+en"
    assert payload["dpi"] == 300
    assert payload["pages_total"] == 3
    assert payload["pages_selected"] == [1, 2, 3]
    assert payload["count"] == 3
    assert len(payload["pages"]) == 3

    for entry, expected_lines in zip(payload["pages"], SCAN_PAGE_LINES, strict=True):
        assert entry["source"] == "ocr"
        assert entry["backend"] == data["backend"]
        assert entry["lang"] == "id+en"
        assert entry["cached"] is False
        assert isinstance(entry["duration_ms"], int) and entry["duration_ms"] >= 0
        assert 0.0 <= entry["confidence"] <= 1.0
        expected = "\n".join(expected_lines)
        # Acceptance criterion: CER <= 5% (or >= 95% words correct).
        assert _cer(expected, entry["text"]) <= 0.05, entry["text"]

    assert (out / ".ocr-cache.json").is_file()

    # Second run must be served entirely from the cache.
    second = cli(
        "ocr",
        str(samples / "scan.pdf"),
        "--out",
        str(out),
        "--format",
        "json",
    )
    assert second.code == 0, second.stderr
    second_data = validate_envelope(second.json())["data"]
    assert second_data["cached_pages"] == 3
    assert second_data["computed_pages"] == 0
    second_payload = _payload(Path(second_data["ocr_json"]))
    assert all(entry["cached"] is True for entry in second_payload["pages"])
    assert [entry["text"] for entry in second_payload["pages"]] == [
        entry["text"] for entry in payload["pages"]
    ]

    # Markdown output stays readable and includes page markers + source markers.
    markdown = cli("ocr", str(samples / "scan.pdf"), "--out", str(out))
    assert markdown.code == 0, markdown.stderr
    assert "doreader ocr" in markdown.stdout
    assert "Backend  :" in markdown.stdout
    assert "<!-- page: 1 -->" in markdown.stdout
    assert "<!-- source: ocr (" in markdown.stdout
    assert "Laporan Hasil Pemeriksaan Tahunan" in markdown.stdout

    # --pages / --lang / --force recompute the selected page only.
    forced = cli(
        "ocr",
        str(samples / "scan.pdf"),
        "--pages",
        "1",
        "--lang",
        "id",
        "--force",
        "--out",
        str(out),
        "--format",
        "json",
    )
    assert forced.code == 0, forced.stderr
    forced_data = validate_envelope(forced.json())["data"]
    assert forced_data["pages"] == [1]
    assert forced_data["lang"] == "id"
    assert forced_data["cached_pages"] == 0
    assert forced_data["computed_pages"] == 1
    assert forced_data["pages_detail"][0]["lang"] == "id"
    forced_payload = _payload(Path(forced_data["ocr_json"]))
    assert forced_payload["pages_selected"] == [1]
    assert forced_payload["count"] == 1


@requires_ocr
def test_ocr_unsupported_language_reports_supported(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    result = cli(
        "ocr",
        str(samples / "scan.pdf"),
        "--lang",
        "fr",
        "--out",
        str(tmp_path / "unsupported-lang"),
        "--format",
        "json",
    )
    assert result.code == 2
    envelope = validate_envelope(result.json())
    assert envelope["error"]["code"] == 2
    assert "fr" in envelope["error"]["message"]
    supported = envelope["error"]["details"]["supported"]
    assert set(supported) == {"id", "en"}


@requires_ocr
def test_ocr_encrypted_pdf_never_leaks_password(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    secret = "PwSalah-ocr-77x"
    wrong = cli(
        "ocr",
        str(samples / "encrypted.pdf"),
        "--password",
        secret,
        "--out",
        str(tmp_path / "wrong"),
        "--format",
        "json",
    )
    assert wrong.code == 3
    validate_envelope(wrong.json())
    assert secret not in wrong.stdout
    assert secret not in wrong.stderr

    ok = cli(
        "ocr",
        str(samples / "encrypted.pdf"),
        "--password",
        "rahasia",
        "--out",
        str(tmp_path / "right"),
        "--format",
        "json",
    )
    assert ok.code == 0, ok.stderr
    envelope = validate_envelope(ok.json())
    assert envelope["status"] == "ok"
    assert envelope["data"]["pages_total"] == 2
    assert envelope["data"]["pages"] == [1, 2]
    for path in (tmp_path / "right").rglob("*"):
        if path.is_file():
            assert secret not in path.read_text(encoding="utf-8", errors="ignore")


@requires_ocr
def test_read_hybrid_records_sources_and_markers(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    bundle = tmp_path / "hybrid-bundle"
    result = cli(
        "read",
        str(samples / "hybrid.pdf"),
        "--no-tables",
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    data = envelope["data"]
    assert data["ocr_mode"] == "auto"
    assert data["ocr_lang"] == "id+en"
    assert data["ocr_backend"] in {"rapidocr", "tesseract"}
    assert data["ocr_pages"] == [3]
    assert set(data["counts"]) == {"pages", "tables", "images"}
    assert data["counts"]["pages"] == 3

    ocr_json = Path(data["outputs"]["ocr"])
    assert ocr_json == (bundle / "ocr.json").resolve()
    assert data["ocr_json"] == str(ocr_json)
    payload = _payload(ocr_json)
    assert payload["command"] == "read"
    assert payload["ocr_mode"] == "auto"
    assert payload["pages_selected"] == [1, 2, 3]
    assert payload["pages_total"] == 3
    assert [entry["page"] for entry in payload["pages"]] == [1, 2, 3]
    assert [entry["source"] for entry in payload["pages"]] == [
        "text-layer",
        "text-layer",
        "ocr",
    ]
    assert payload["pages"][0]["confidence"] is None
    assert payload["pages"][1]["confidence"] is None
    assert payload["pages"][2]["confidence"] is not None
    assert payload["pages"][2]["backend"] == data["ocr_backend"]
    assert payload["pages"][2]["lang"] == "id+en"
    assert (
        _cer("\n".join(HYBRID_SCAN_LINES), payload["pages"][2]["text"]) <= 0.05
    )

    content = (bundle / "content.md").read_text(encoding="utf-8")
    assert content.count("<!-- source: text-layer -->") == 2
    assert content.count(f"<!-- source: ocr ({data['ocr_backend']}") == 1
    for page in (1, 2, 3):
        assert f"<!-- page: {page} -->" in content
    assert "Halaman pertama laporan hibrida" in content
    assert "Halaman kedua menjelaskan metode" in content
    assert payload["pages"][2]["text"] in content
    manifest = _payload(Path(data["outputs"]["manifest"]))
    assert manifest["outputs"]["ocr"] == str(ocr_json)

    # Second read reuses the OCR cache for page 3.
    cached = cli(
        "read",
        str(samples / "hybrid.pdf"),
        "--no-tables",
        "--out",
        str(bundle),
        "--format",
        "json",
    )
    assert cached.code == 0, cached.stderr
    cached_payload = _payload(Path(validate_envelope(cached.json())["data"]["outputs"]["ocr"]))
    assert cached_payload["pages"][2]["cached"] is True


def test_read_ocr_never_does_not_touch_backend(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    bundle = tmp_path / "never"
    # Any backend probe would raise exit 2 for an unknown override; --ocr never
    # must succeed without selecting or importing a backend.
    result = cli(
        "read",
        str(samples / "hybrid.pdf"),
        "--no-tables",
        "--ocr",
        "never",
        "--out",
        str(bundle),
        "--format",
        "json",
        env={"DOREADER_OCR_BACKEND": "must-not-be-used"},
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["ocr_mode"] == "never"
    assert data["ocr_pages"] == []
    assert data["ocr_backend"] is None
    assert data["outputs"]["ocr"] is None
    assert not (bundle / "ocr.json").exists()
    assert not (bundle / ".ocr-cache.json").exists()
    content = (bundle / "content.md").read_text(encoding="utf-8")
    assert "<!-- source:" not in content
    assert "Halaman pertama laporan hibrida" in content
    assert any("--ocr never" in warning for warning in envelope["warnings"])


def test_read_auto_skips_ocr_when_all_pages_have_text_layer(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    bundle = tmp_path / "full-text"
    result = cli(
        "read",
        str(samples / "tables.pdf"),
        "--no-tables",
        "--out",
        str(bundle),
        "--format",
        "json",
        env={"DOREADER_OCR_BACKEND": "must-not-be-used"},
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    data = envelope["data"]
    assert data["ocr_mode"] == "auto"
    assert data["ocr_pages"] == []
    assert data["outputs"]["ocr"] is None
    assert not (bundle / "ocr.json").exists()
    content = (bundle / "content.md").read_text(encoding="utf-8")
    assert "<!-- source:" not in content
    assert "Laporan tabel sintetis halaman 1." in content


def test_read_auto_without_backend_warns_and_keeps_text_layer(
    cli, samples: Path, tmp_path: Path, validate_envelope
):
    bundle = tmp_path / "hybrid-no-backend"
    result = cli(
        "read",
        str(samples / "hybrid.pdf"),
        "--no-tables",
        "--out",
        str(bundle),
        "--format",
        "json",
        env={"DOREADER_OCR_BACKEND": "none"},
    )
    assert result.code == 0, result.stderr
    envelope = validate_envelope(result.json())
    assert envelope["status"] == "ok"
    data = envelope["data"]
    assert data["ocr_pages"] == []
    assert data["outputs"]["ocr"] is None
    assert not (bundle / "ocr.json").exists()
    joined = " ".join(envelope["warnings"])
    assert "backend OCR tidak tersedia" in joined
    assert INSTALL_HINT in joined
    assert INSTALL_HINT in envelope["next"]
    content = (bundle / "content.md").read_text(encoding="utf-8")
    assert "Halaman pertama laporan hibrida" in content
    assert "Halaman kedua menjelaskan metode" in content
