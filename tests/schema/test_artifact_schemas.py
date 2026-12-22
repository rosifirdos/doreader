"""JSON Schema validation for on-disk artifacts.

Covers E9 and FR-16, FR-20, FR-24, FR-31, FR-43, FR-46, FR-50, FR-63, FR-67.

Covers ``meta.json``, ``tables.json``, ``images.json``, ``ocr.json`` and the
single-document bundle ``manifest.json`` against real CLI output produced from
the synthetic fixtures.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import ROOT
from doreader.detect import detect_file
from doreader.pdf.ocr import run_ocr_command
from jsonschema import Draft202012Validator

SCHEMA_DIR = Path(__file__).resolve().parent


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
    result = {}
    for name in names:
        schema = _load(name)
        Draft202012Validator.check_schema(schema)
        assert schema["$schema"].endswith("2020-12/schema")
        result[name] = Draft202012Validator(schema)
    return result


def _assert_valid(validators, schema_name: str, instance: dict) -> None:
    errors = sorted(
        validators[schema_name].iter_errors(instance),
        key=lambda err: list(err.path),
    )
    assert not errors, f"{schema_name} tidak valid: " + "; ".join(
        f"{list(err.path)}: {err.message}" for err in errors
    )


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_all_schema_files_are_valid_draft_2020_12(validators):
    assert set(validators) == {
        "envelope.schema.json",
        "meta.schema.json",
        "tables.schema.json",
        "images.schema.json",
        "ocr.schema.json",
        "read-manifest.schema.json",
    }


def test_pdf_artifacts_match_schemas(cli, samples: Path, tmp_path: Path, validators):
    bundle = tmp_path / "pdf-bundle"
    result = cli(
        "read",
        str(samples / "tables.pdf"),
        "--out",
        str(bundle),
        "--images",
        "--format",
        "json",
        env={"DOREADER_OCR_BACKEND": "none"},
    )
    assert result.code == 0, result.stderr
    _assert_valid(validators, "envelope.schema.json", result.json())

    meta = _read_json(bundle / "meta.json")
    _assert_valid(validators, "meta.schema.json", meta)
    assert meta["format"] == "pdf"

    tables = _read_json(bundle / "tables" / "tables.json")
    _assert_valid(validators, "tables.schema.json", tables)
    assert tables["format"] == "pdf" and tables["count"] == 3

    images = _read_json(bundle / "images" / "images.json")
    _assert_valid(validators, "images.schema.json", images)
    assert images["format"] == "pdf"

    manifest = _read_json(bundle / "manifest.json")
    _assert_valid(validators, "read-manifest.schema.json", manifest)
    assert manifest["command"] == "read"
    assert manifest["source"]["format"] == "pdf"
    assert manifest["outputs"]["tables_json"] == str((bundle / "tables" / "tables.json").resolve())


def test_pdf_images_and_pdf_metadata_artifacts(cli, samples: Path, tmp_path: Path, validators):
    out = tmp_path / "pdf-images"
    result = cli(
        "images", str(samples / "images.pdf"), "--out", str(out), "--format", "json"
    )
    assert result.code == 0, result.stderr
    _assert_valid(validators, "envelope.schema.json", result.json())
    images = _read_json(out / "images" / "images.json")
    _assert_valid(validators, "images.schema.json", images)
    assert images["format"] == "pdf" and images["count"] >= 1

    meta_result = cli("metadata", str(samples / "rich.pdf"), "--format", "json")
    assert meta_result.code == 0, meta_result.stderr
    _assert_valid(validators, "meta.schema.json", meta_result.json()["data"])


def test_docx_artifacts_match_schemas(cli, samples: Path, tmp_path: Path, validators):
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
    _assert_valid(validators, "envelope.schema.json", result.json())

    meta = _read_json(bundle / "meta.json")
    _assert_valid(validators, "meta.schema.json", meta)
    assert meta["format"] == "docx"

    tables = _read_json(bundle / "tables" / "tables.json")
    _assert_valid(validators, "tables.schema.json", tables)
    assert tables["format"] == "docx" and tables["count"] == 3

    images = _read_json(bundle / "images" / "images.json")
    _assert_valid(validators, "images.schema.json", images)
    assert images["format"] == "docx"

    manifest = _read_json(bundle / "manifest.json")
    _assert_valid(validators, "read-manifest.schema.json", manifest)
    assert manifest["source"]["format"] == "docx"
    assert manifest["tracked_changes"] == "final"
    assert len(manifest["headers_footers"]) == 2
    assert manifest["counts"]["sections"] == 2


def test_docx_images_and_metadata_artifacts(cli, samples: Path, tmp_path: Path, validators):
    out = tmp_path / "docx-images"
    result = cli(
        "images", str(samples / "images.docx"), "--out", str(out), "--format", "json"
    )
    assert result.code == 0, result.stderr
    images = _read_json(out / "images" / "images.json")
    _assert_valid(validators, "images.schema.json", images)
    assert images["format"] == "docx" and images["count"] == 3

    meta_result = cli("metadata", str(samples / "rich.docx"), "--format", "json")
    assert meta_result.code == 0, meta_result.stderr
    _assert_valid(validators, "meta.schema.json", meta_result.json()["data"])


def test_metadata_for_minimal_documents_matches_schemas(cli, samples: Path, validators):
    for name in ("single.pdf", "minimal.docx"):
        result = cli("metadata", str(samples / name), "--format", "json")
        assert result.code == 0, result.stderr
        _assert_valid(validators, "meta.schema.json", result.json()["data"])


def test_ocr_json_matches_schema_with_fake_backend(
    monkeypatch, samples: Path, tmp_path: Path, validators
):
    from doreader.ocr import OcrBackend

    class FakeBackend(OcrBackend):
        name = "fakeocr"
        dist = "fake"
        is_default = True

        def available(self) -> bool:
            return True

        def languages(self) -> list[str]:
            return ["id", "en"]

        def recognize(self, image, lang="id+en"):
            return {"text": "Teks OCR sintetis", "confidence": 0.9123}

    monkeypatch.setattr("doreader.pdf.ocr.select_backend", lambda: FakeBackend())
    out = tmp_path / "ocr-out"
    detection = detect_file(samples / "scan.pdf")
    output = run_ocr_command(
        detection,
        pages_spec="1",
        lang="id+en",
        out_dir=str(out),
        force=False,
        dpi=300,
    )
    assert output.status == "ok"
    payload = _read_json(out / "ocr.json")
    _assert_valid(validators, "ocr.schema.json", payload)
    assert payload["command"] == "ocr"
    assert payload["count"] == 1
    assert payload["pages"][0]["source"] == "ocr"

    # read --ocr auto writes the same schema with command="read" + ocr_mode.
    monkeypatch.setattr("doreader.pipeline.bundle.select_backend", lambda: FakeBackend())
    bundle = tmp_path / "read-ocr"
    result = _read_with_monkeypatched_backend(samples, bundle)
    assert result.code == 0, result.stderr
    read_ocr = _read_json(bundle / "ocr.json")
    _assert_valid(validators, "ocr.schema.json", read_ocr)
    assert read_ocr["command"] == "read"
    assert read_ocr["ocr_mode"] == "auto"
    read_manifest = _read_json(bundle / "manifest.json")
    _assert_valid(validators, "read-manifest.schema.json", read_manifest)
    assert read_manifest["outputs"]["ocr"] == str((bundle / "ocr.json").resolve())


def _read_with_monkeypatched_backend(samples: Path, bundle: Path):
    """Run the CLI in-process so the monkeypatched backend is used."""

    import io
    from contextlib import redirect_stdout

    from doreader.cli import main

    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = main(
            [
                "read",
                str(samples / "hybrid.pdf"),
                "--out",
                str(bundle),
                "--ocr",
                "auto",
                "--format",
                "json",
            ]
        )

    class Result:
        def __init__(self, returncode: int, stdout: str) -> None:
            self.code = returncode
            self.stdout = stdout
            self.stderr = ""

    return Result(code, buffer.getvalue())


def test_artifact_schemas_reject_invalid_payloads(validators):
    with pytest.raises(AssertionError):
        _assert_valid(validators, "meta.schema.json", {"format": "pdf"})
    with pytest.raises(AssertionError):
        _assert_valid(
            validators,
            "tables.schema.json",
            {"schema_version": "1.0", "format": "docx", "sections": 1},
        )
    with pytest.raises(AssertionError):
        _assert_valid(
            validators,
            "images.schema.json",
            {"schema_version": "1.0", "format": "pdf"},
        )
    with pytest.raises(AssertionError):
        _assert_valid(
            validators,
            "ocr.schema.json",
            {"schema_version": "1.0", "command": "ocr"},
        )
    with pytest.raises(AssertionError):
        _assert_valid(
            validators,
            "read-manifest.schema.json",
            {"schema_version": "1.0", "command": "read"},
        )
    assert ROOT.name  # sanity: repo root resolved
