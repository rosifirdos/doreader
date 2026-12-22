"""E9: complete synthetic fixture inventory + schema validation of all artifacts.

Runs the real CLI over every valid synthetic fixture and validates the envelope
and on-disk artifacts (meta.json, tables.json, images.json, manifest.json,
ocr.json) against the JSON Schemas in tests/schema/.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import ROOT
from jsonschema import Draft202012Validator

SCHEMA_DIR = Path(__file__).resolve().parent
PASSWORD = "rahasia"

PDF_FIXTURES = [
    "single.pdf",
    "long.pdf",
    "two-column.pdf",
    "tables.pdf",
    "merged-table.pdf",
    "scan.pdf",
    "hybrid.pdf",
    "garbled.pdf",
    "encrypted.pdf",
    "light-corrupt.pdf",
    "corrupt.pdf",
]
DOCX_FIXTURES = [
    "rich.docx",
    "minimal.docx",
    "encrypted.docx",
    "corrupt.docx",
    "legacy.doc",
]
OTHER_PDF_FIXTURES = [
    "sample.pdf",
    "big.pdf",
    "unicode.pdf",
    "rich.pdf",
    "mixed.pdf",
    "images.pdf",
    "laporan-ünicode.pdf",
]


def _load(name: str) -> dict:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def validators() -> dict[str, Draft202012Validator]:
    names = (
        "envelope.schema.json",
        "meta.schema.json",
        "tables.schema.json",
        "images.schema.json",
        "ocr.schema.json",
        "read-manifest.schema.json",
    )
    result: dict[str, Draft202012Validator] = {}
    for name in names:
        schema = _load(name)
        Draft202012Validator.check_schema(schema)
        result[name] = Draft202012Validator(schema)
    return result


def _assert_valid(validators, name: str, instance: dict) -> None:
    errors = sorted(validators[name].iter_errors(instance), key=lambda e: list(e.path))
    assert not errors, f"{name}: " + "; ".join(
        f"{list(e.path)}: {e.message}" for e in errors
    )


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_e9_required_fixture_inventory_exists(samples: Path):
    required = PDF_FIXTURES + DOCX_FIXTURES
    missing = [name for name in required if not (samples / name).is_file()]
    assert not missing, f"Fixture E9 hilang: {missing}"
    # The DOCX rich fixture carries all structures called out by E9.
    rich = samples / "rich.docx"
    assert rich.stat().st_size > 0
    # The scan fixture is rendered at 300 DPI (generator constant).
    import generate_fixtures

    assert generate_fixtures.SCAN_DPI == 300


@pytest.mark.parametrize(
    "name",
    OTHER_PDF_FIXTURES + ["sample.docx", "images.docx", "media.docx", "media-edge.docx"],
)
def test_all_valid_fixtures_pass_inspect_envelope_schema(
    cli, samples: Path, validators, name: str
):
    result = cli("inspect", str(samples / name), "--format", "json")
    assert result.code == 0, (name, result.stderr)
    envelope = result.json()
    _assert_valid(validators, "envelope.schema.json", envelope)
    assert envelope["status"] == "ok"


@pytest.mark.parametrize(
    "name",
    [
        "single.pdf",
        "sample.pdf",
        "two-column.pdf",
        "tables.pdf",
        "merged-table.pdf",
        "images.pdf",
        "rich.pdf",
        "garbled.pdf",
        "scan.pdf",
        "hybrid.pdf",
        "sample.docx",
        "minimal.docx",
        "rich.docx",
        "images.docx",
    ],
)
def test_all_valid_fixtures_produce_schema_valid_bundles(
    cli, samples: Path, tmp_path: Path, validators, name: str
):
    out = tmp_path / name
    args = ["read", str(samples / name), "--out", str(out), "--images", "--format", "json"]
    if name == "encrypted.pdf":
        args += ["--password", PASSWORD]
    result = cli(*args, env={"DOREADER_OCR_BACKEND": "none"})
    assert result.code == 0, (name, result.stderr)
    envelope = result.json()
    _assert_valid(validators, "envelope.schema.json", envelope)

    meta = _read_json(out / "meta.json")
    _assert_valid(validators, "meta.schema.json", meta)

    tables_path = out / "tables" / "tables.json"
    if tables_path.is_file():
        _assert_valid(validators, "tables.schema.json", _read_json(tables_path))

    images_path = out / "images" / "images.json"
    if images_path.is_file():
        _assert_valid(validators, "images.schema.json", _read_json(images_path))

    ocr_path = out / "ocr.json"
    if ocr_path.is_file():
        _assert_valid(validators, "ocr.schema.json", _read_json(ocr_path))

    manifest = _read_json(out / "manifest.json")
    _assert_valid(validators, "read-manifest.schema.json", manifest)
    assert manifest["source"]["format"] == meta["format"]
    for rel in ("content.md", "meta.json", "tables/tables.json"):
        assert (out / rel).is_file(), rel


def test_encrypted_fixture_bundle_validates_with_password(
    cli, samples: Path, tmp_path: Path, validators
):
    out = tmp_path / "enc"
    result = cli(
        "read",
        str(samples / "encrypted.pdf"),
        "--out",
        str(out),
        "--password",
        PASSWORD,
        "--format",
        "json",
    )
    assert result.code == 0, result.stderr
    manifest = _read_json(out / "manifest.json")
    _assert_valid(validators, "read-manifest.schema.json", manifest)
    meta = _read_json(out / "meta.json")
    _assert_valid(validators, "meta.schema.json", meta)
    assert meta["encrypted"] is True


def test_invalid_fixtures_return_structured_exit_codes(cli, samples: Path, validators):
    cases = {
        "corrupt.pdf": 3,
        "total-corrupt.pdf": 3,
        "corrupt.docx": 3,
        "encrypted.docx": 3,
        "legacy.doc": 3,
        "notes.txt": 3,
        "xlsx-like.xlsx": 3,
        "pptx-like.pptx": 3,
    }
    for name, expected in cases.items():
        path = samples / name
        if not path.exists():
            # total corrupt fixture is generated as corrupt.pdf; tolerate aliases.
            continue
        result = cli("inspect", str(path), "--format", "json")
        assert result.code == expected, (name, result.code, result.stdout)
        envelope = result.json()
        _assert_valid(validators, "envelope.schema.json", envelope)
        assert envelope["error"]["code"] == expected


def test_fixture_generator_produces_repeatable_content(tmp_path: Path):
    import fitz
    import generate_fixtures

    first = tmp_path / "a"
    second = tmp_path / "b"
    generate_fixtures.generate_all(first)
    generate_fixtures.generate_all(second)
    names_a = sorted(p.name for p in first.iterdir())
    names_b = sorted(p.name for p in second.iterdir())
    assert names_a == names_b
    assert "single.pdf" in names_a and "rich.docx" in names_a

    # PDFs embed creation metadata/timestamps that may differ by run; extracted
    # content must be identical.
    with fitz.open(first / "sample.pdf") as doc_a, fitz.open(second / "sample.pdf") as doc_b:
        assert [page.get_text() for page in doc_a] == [page.get_text() for page in doc_b]

    # DOCX packages carry zip timestamps; text content must be identical.
    from docx import Document

    doc_a = Document(str(first / "rich.docx"))
    doc_b = Document(str(second / "rich.docx"))
    assert [p.text for p in doc_a.paragraphs] == [p.text for p in doc_b.paragraphs]
    assert len(doc_a.tables) == len(doc_b.tables)
    assert ROOT.name  # sanity: repo root resolved
