"""Unit tests for real format detection via magic bytes (detect.py)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from doreader.detect import (
    EXTENSION_FORMATS,
    FORMAT_LABELS,
    SUPPORTED_FORMATS,
    detect_file,
    detect_format,
    hint_for_format,
    unsupported_error,
)
from doreader.result import UnsupportedInputError, UsageError

EXPECTED_FORMATS = {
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


@pytest.mark.parametrize(("name", "expected"), sorted(EXPECTED_FORMATS.items()))
def test_detect_format_from_content(samples: Path, name: str, expected: tuple[str, bool]):
    fmt, supported = expected
    path = samples / name
    assert detect_format(path) == fmt
    detection = detect_file(path)
    assert detection.format == fmt
    assert detection.supported is supported
    assert detection.size_bytes == path.stat().st_size
    assert detection.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


def test_supported_formats_constant():
    assert SUPPORTED_FORMATS == ("pdf", "docx")
    assert set(SUPPORTED_FORMATS) == {fmt for fmt, ok in EXPECTED_FORMATS.values() if ok}


def test_detection_to_dict_and_source(samples: Path):
    det = detect_file(samples / "sample.pdf")
    payload = det.to_dict()
    assert payload["path"] == str(det.path.resolve())
    assert payload["format"] == "pdf"
    assert payload["format_label"] == "PDF"
    assert payload["supported"] is True
    assert payload["extension"] == ".pdf"
    assert payload["extension_ok"] is True
    assert len(payload["sha256"]) == 64

    source = det.to_source()
    assert source.path == payload["path"]
    assert source.format == "pdf"
    assert source.size_bytes == payload["size_bytes"]
    assert source.sha256 == payload["sha256"]


def test_extension_mismatch_is_flagged_but_processed(samples: Path):
    mismatched = detect_file(samples / "fake.pdf")
    assert mismatched.format == "docx"
    assert mismatched.supported is True
    assert mismatched.extension == ".pdf"
    assert mismatched.extension_ok is False

    matching = detect_file(samples / "sample.docx")
    assert matching.extension_ok is True


def test_file_without_extension_is_not_penalised(samples: Path):
    det = detect_file(samples / "no-extension")
    assert det.format == "pdf"
    assert det.extension == ""
    assert det.extension_ok is True


def test_uppercase_extension_is_normalised(samples: Path, tmp_path: Path):
    target = tmp_path / "LAPORAN.PDF"
    target.write_bytes((samples / "sample.pdf").read_bytes())
    det = detect_file(target)
    assert det.extension == ".pdf"
    assert det.extension_ok is True


def test_pdf_magic_found_with_leading_junk(tmp_path: Path):
    path = tmp_path / "prefixed.pdf"
    path.write_bytes(b"JUNK" + b"%PDF-1.7\n" + b"\x00" * 32)
    assert detect_format(path) == "pdf"


def test_missing_file_raises_usage_error(tmp_path: Path):
    with pytest.raises(UsageError) as info:
        detect_file(tmp_path / "tidak-ada.pdf")
    assert info.value.code == 2
    assert info.value.hint
    assert "tidak ditemukan" in info.value.message.lower()


def test_directory_raises_usage_error(tmp_path: Path):
    folder = tmp_path / "folder.pdf"
    folder.mkdir()
    with pytest.raises(UsageError) as info:
        detect_file(folder)
    assert info.value.code == 2
    assert "folder" in info.value.message.lower()


@pytest.mark.parametrize("name", sorted(EXPECTED_FORMATS))
def test_unsupported_error_shape(samples: Path, name: str):
    fmt, supported = EXPECTED_FORMATS[name]
    if supported:
        pytest.skip("format didukung")
    det = detect_file(samples / name)
    err = unsupported_error(det)
    assert isinstance(err, UnsupportedInputError)
    assert err.code == 3
    payload = err.to_dict()
    assert payload["code"] == 3
    assert payload["hint"]
    assert payload["next"] == ["doreader doctor"]
    assert payload["details"]["format"] == fmt
    assert err.source is not None
    assert err.source.to_dict()["sha256"] == det.sha256


@pytest.mark.parametrize("fmt", sorted(EXPECTED_FORMATS.values()))
def test_every_format_has_label_and_hint(fmt: tuple[str, bool]):
    name = fmt[0]
    assert name in FORMAT_LABELS
    assert FORMAT_LABELS[name]
    assert hint_for_format(name)


def test_specific_hints_are_actionable():
    assert "docx" in hint_for_format("doc").lower()
    assert "enkripsi" in hint_for_format("office-encrypted").lower()
    assert "kosong" in hint_for_format("empty").lower()
    assert "rusak" in hint_for_format("corrupt-zip").lower()
    assert "presentasi" in hint_for_format("pptx").lower()
    assert "spreadsheet" in hint_for_format("xlsx").lower()
    assert "PDF dan DOCX" in hint_for_format("unknown")


def test_extension_map_stays_consistent():
    assert EXTENSION_FORMATS[".pdf"] == "pdf"
    assert EXTENSION_FORMATS[".docx"] == "docx"
    assert EXTENSION_FORMATS[".doc"] == "doc"
