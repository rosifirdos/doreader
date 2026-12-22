"""Golden output tests for PDF/DOCX read bundles (E9, FR-11, FR-20, FR-41, FR-43, FR-63).

Golden files live in ``tests/golden/``:
- exact ``content.md`` for the PDF tables fixture and rich DOCX fixture
- exact CSV output for extracted tables
- normalized JSON artifacts (paths/sha replaced, non-deterministic fields removed)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from conftest import ROOT

GOLDEN_DIR = ROOT / "tests" / "golden"

_PATH_KEYS = {"path", "bundle", "content", "meta", "manifest", "tables_json", "images_json", "ocr"}
_SHA_KEYS = {"sha256"}
_VOLATILE_KEYS = {"duration_ms", "generated_at"}


def _normalize(value: Any, replacements: dict[str, str]) -> Any:
    if isinstance(value, dict):
        normalized = {}
        for key, item in value.items():
            if key in _VOLATILE_KEYS:
                continue
            if isinstance(item, str):
                text = item
                for old, new in replacements.items():
                    text = text.replace(old, new)
                if key in _SHA_KEYS:
                    text = "<sha256>"
                normalized[key] = text
            else:
                normalized[key] = _normalize(item, replacements)
        return normalized
    if isinstance(value, list):
        return [_normalize(item, replacements) for item in value]
    if isinstance(value, str):
        text = value
        for old, new in replacements.items():
            text = text.replace(old, new)
        return text
    return value


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _assert_golden_json(actual: Any, golden_path: Path) -> None:
    expected = _load_json(golden_path)
    assert actual == expected, f"Golden mismatch: {golden_path.name}"


def test_pdf_read_bundle_matches_golden_output(cli, samples: Path, tmp_path: Path):
    bundle = tmp_path / "pdf-bundle"
    result = cli(
        "read",
        str(samples / "tables.pdf"),
        "--out",
        str(bundle),
        "--format",
        "json",
        env={"DOREADER_OCR_BACKEND": "none"},
    )
    assert result.code == 0, result.stderr

    golden_content = (GOLDEN_DIR / "pdf-read-content.md").read_text(encoding="utf-8")
    assert (bundle / "content.md").read_text(encoding="utf-8") == golden_content

    golden_tables = sorted((GOLDEN_DIR / "pdf-tables").glob("*.csv"))
    written_tables = sorted((bundle / "tables").glob("*.csv"))
    assert [p.name for p in written_tables] == [p.name for p in golden_tables]
    for written, golden in zip(written_tables, golden_tables, strict=True):
        assert written.read_text(encoding="utf-8") == golden.read_text(encoding="utf-8")

    replacements = {
        str(bundle.resolve()): "<BUNDLE>",
        str((samples / "tables.pdf").resolve()): "<SAMPLE>",
        str(samples.resolve()): "<SAMPLES>",
    }
    meta = _normalize(_load_json(bundle / "meta.json"), replacements)
    _assert_golden_json(meta, GOLDEN_DIR / "pdf-meta.json")

    tables = _normalize(_load_json(bundle / "tables" / "tables.json"), replacements)
    _assert_golden_json(tables, GOLDEN_DIR / "pdf-tables.json")

    manifest = _normalize(_load_json(bundle / "manifest.json"), replacements)
    _assert_golden_json(manifest, GOLDEN_DIR / "pdf-manifest.json")


def test_docx_read_bundle_matches_golden_output(cli, samples: Path, tmp_path: Path):
    bundle = tmp_path / "docx-bundle"
    result = cli(
        "read",
        str(samples / "rich.docx"),
        "--out",
        str(bundle),
        "--images",
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr

    golden_content = (GOLDEN_DIR / "docx-read-content.md").read_text(encoding="utf-8")
    assert (bundle / "content.md").read_text(encoding="utf-8") == golden_content

    golden_tables = sorted((GOLDEN_DIR / "docx-tables").glob("*.csv"))
    written_tables = sorted((bundle / "tables").glob("*.csv"))
    assert [p.name for p in written_tables] == [p.name for p in golden_tables]
    for written, golden in zip(written_tables, golden_tables, strict=True):
        assert written.read_text(encoding="utf-8") == golden.read_text(encoding="utf-8")

    replacements = {
        str(bundle.resolve()): "<BUNDLE>",
        str((samples / "rich.docx").resolve()): "<SAMPLE>",
        str(samples.resolve()): "<SAMPLES>",
    }
    meta = _normalize(_load_json(bundle / "meta.json"), replacements)
    _assert_golden_json(meta, GOLDEN_DIR / "docx-meta.json")

    tables = _normalize(_load_json(bundle / "tables" / "tables.json"), replacements)
    _assert_golden_json(tables, GOLDEN_DIR / "docx-tables.json")

    images = _normalize(_load_json(bundle / "images" / "images.json"), replacements)
    _assert_golden_json(images, GOLDEN_DIR / "docx-images.json")

    manifest = _normalize(_load_json(bundle / "manifest.json"), replacements)
    _assert_golden_json(manifest, GOLDEN_DIR / "docx-manifest.json")
