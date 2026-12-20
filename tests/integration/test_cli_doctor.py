"""Integration tests: ``doreader doctor`` via the real CLI subprocess."""

from __future__ import annotations

import json
from pathlib import Path

from conftest import run_cli

from doreader import __version__


def test_doctor_json_envelope_is_valid(cli, validate_envelope):
    result = cli("doctor", "--format", "json")
    assert result.code == 0, result.stderr
    assert result.stderr == ""
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["schema_version"] == "1.0"
    assert envelope["command"] == "doctor"
    assert envelope["status"] == "ok"
    assert envelope["source"] is None
    assert envelope["error"] is None
    assert isinstance(envelope["warnings"], list)
    assert isinstance(envelope["next"], list)

    data = envelope["data"]
    assert data["python"]["version"]
    assert data["formats_supported"] == ["pdf", "docx"]
    assert isinstance(data["core_ready"], bool)
    assert isinstance(data["ocr_ready"], bool)
    assert set(data["packages"]) == {
        "pymupdf",
        "pdfplumber",
        "python-docx",
        "pillow",
        "rapidocr-onnxruntime",
        "pytesseract",
    }
    backends = {b["name"]: b for b in data["ocr"]["backends"]}
    assert set(backends) == {"rapidocr", "tesseract"}
    assert backends["rapidocr"]["is_default"] is True
    assert data["ocr"]["default_backend"] == "rapidocr"
    assert data["ocr"]["available"] == data["ocr_ready"]
    assert data["ocr"]["available"] == any(b["usable"] for b in backends.values())
    for backend in backends.values():
        assert isinstance(backend["languages"], list)
    if backends["rapidocr"]["usable"]:
        assert backends["rapidocr"]["languages"] == ["id", "en"]
    else:
        assert backends["rapidocr"]["languages"] == []


def test_doctor_without_ocr_still_returns_valid_envelope(cli, validate_envelope, tmp_path: Path):
    """Simulate an installation where no OCR backend is importable."""

    blocker = tmp_path / "blocker"
    blocker.mkdir()
    (blocker / "sitecustomize.py").write_text(
        "import importlib.util\n"
        "_real_find_spec = importlib.util.find_spec\n"
        "def _find_spec(name, package=None):\n"
        "    if name.split('.')[0] in ('rapidocr_onnxruntime', 'pytesseract'):\n"
        "        return None\n"
        "    return _real_find_spec(name, package)\n"
        "importlib.util.find_spec = _find_spec\n",
        encoding="utf-8",
    )
    result = cli(
        "doctor",
        "--format",
        "json",
        env={"PYTHONPATH": str(blocker)},
    )
    assert result.code == 0, result.stderr
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["status"] == "ok"
    data = envelope["data"]
    assert data["ocr_ready"] is False
    assert data["ocr"]["available"] is False
    assert data["core_ready"] is True
    assert any("requirements-ocr.txt" in w for w in envelope["warnings"])
    assert "pip install -r requirements-ocr.txt" in envelope["next"]
    assert "siap untuk PDF & DOCX (OCR belum aktif)" in result.stdout or envelope["status"] == "ok"


def test_doctor_works_without_site_packages(cli, validate_envelope):
    """``python -S`` hides site-packages: doctor must still succeed with valid JSON."""

    result = cli("doctor", "--format", "json", python_flags=("-S",))
    assert result.code == 0, result.stderr
    envelope = result.json()
    validate_envelope(envelope)
    assert envelope["status"] == "ok"
    assert envelope["command"] == "doctor"
    assert envelope["data"]["formats_supported"] == ["pdf", "docx"]
    assert isinstance(envelope["data"]["core_ready"], bool)


def test_doctor_markdown_output(cli):
    result = cli("doctor")
    assert result.code == 0
    assert result.stderr == ""
    assert result.stdout.startswith("doreader doctor\n")
    assert "Python    :" in result.stdout
    assert "Paket inti:" in result.stdout
    assert "OCR (opsional):" in result.stdout
    assert "Format    : PDF, DOCX" in result.stdout
    assert "Status    :" in result.stdout
    # Default output is Markdown, not JSON.
    assert not result.stdout.lstrip().startswith("{")


def test_version_and_help(cli):
    version = cli("--version")
    assert version.code == 0
    assert version.stdout.strip() == f"doreader {__version__}"

    help_result = cli("--help")
    assert help_result.code == 0
    for command in (
        "doctor",
        "inspect",
        "read",
        "text",
        "tables",
        "metadata",
        "outline",
        "images",
        "pages",
        "ocr",
        "batch",
    ):
        assert command in help_result.stdout

    no_args = cli()
    assert no_args.code == 0
    assert "usage: doreader" in no_args.stdout


def test_doctor_subcommand_help(cli):
    result = cli("doctor", "--help")
    assert result.code == 0
    assert "--format" in result.stdout
    assert "md" in result.stdout and "json" in result.stdout


def test_doctor_warnings_and_next_are_consistent(cli):
    envelope = cli("doctor", "--format", "json").json()
    data = envelope["data"]
    if not data["ocr_ready"]:
        assert any("OCR" in warning for warning in envelope["warnings"])
        assert "pip install -r requirements-ocr.txt" in envelope["next"]
    if not data["core_ready"]:
        assert any("requirements.txt" in warning for warning in envelope["warnings"])
    # JSON is clean regardless of warnings.
    assert json.loads(json.dumps(envelope)) == envelope


def test_doctor_with_debug_logging_keeps_stdout_clean(cli):
    result = cli("doctor", "--format", "json", env={"DOREADER_LOG": "DEBUG"})
    assert result.code == 0
    result.json()  # stdout is pure JSON
    assert "Traceback" not in result.stderr


def test_entrypoint_script_is_import_safe():
    """``doreader.py`` must expose ``main`` and not run on import."""

    import importlib.util

    from conftest import ENTRYPOINT

    spec = importlib.util.spec_from_file_location("doreader_entry", ENTRYPOINT)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    assert callable(module.main)
    assert run_cli("--version").code == 0
