"""Unit tests for environment probing (doctor.py)."""

from __future__ import annotations

import subprocess

from doreader import doctor

CORE_MODULES = {"fitz", "pymupdf", "pdfplumber", "docx", "PIL"}
DIST_TO_MODULE = {
    "PyMuPDF": "fitz",
    "pdfplumber": "pdfplumber",
    "python-docx": "docx",
    "Pillow": "PIL",
    "rapidocr-onnxruntime": "rapidocr_onnxruntime",
    "pytesseract": "pytesseract",
}


def _setup_env(
    monkeypatch,
    *,
    core: bool = True,
    rapid: bool = False,
    pytesseract: bool = False,
    binary: str | None = None,
):
    def fake_find(module: str) -> bool:
        if module in CORE_MODULES:
            return core
        if module == "rapidocr_onnxruntime":
            return rapid
        if module == "pytesseract":
            return pytesseract
        return False

    def fake_version(dist: str) -> str | None:
        module = DIST_TO_MODULE.get(dist)
        return f"9.{module}" if module and fake_find(module) else None

    monkeypatch.setattr(doctor, "_module_available", fake_find)
    monkeypatch.setattr(doctor, "_dist_version", fake_version)
    monkeypatch.setattr(doctor, "_tesseract_binary", lambda: binary)


def test_doctor_ok_without_ocr(monkeypatch):
    _setup_env(monkeypatch, core=True, rapid=False, pytesseract=False, binary=None)
    out = doctor.collect_doctor()
    data = out.data
    assert out.status == "ok"
    assert data["core_ready"] is True
    assert data["ocr_ready"] is False
    assert data["ocr"]["available"] is False
    assert data["ocr"]["default_backend"] == "rapidocr"
    assert data["formats_supported"] == ["pdf", "docx"]
    for key in doctor.CORE_KEYS:
        assert data["packages"][key]["installed"] is True
        assert data["packages"][key]["required"] is True
    assert any("requirements-ocr.txt" in w for w in out.warnings)
    assert out.next == ["pip install -r requirements-ocr.txt"]
    assert "siap untuk PDF & DOCX (OCR belum aktif)" in out.markdown
    assert "[missing] rapidocr" in out.markdown
    assert "Format    : PDF, DOCX" in out.markdown


def test_doctor_missing_core_packages(monkeypatch):
    _setup_env(monkeypatch, core=False, rapid=False, binary=None)
    out = doctor.collect_doctor()
    data = out.data
    assert out.status == "ok"
    assert data["core_ready"] is False
    assert data["ocr_ready"] is False
    assert any("requirements.txt" in w and "requirements-ocr" not in w for w in out.warnings)
    assert out.next == ["pip install -r requirements.txt"]
    assert "belum siap" in out.markdown
    for key in doctor.CORE_KEYS:
        assert data["packages"][key]["installed"] is False
        assert data["packages"][key]["version"] is None


def test_doctor_with_rapidocr_available(monkeypatch):
    _setup_env(monkeypatch, core=True, rapid=True, binary=None)
    out = doctor.collect_doctor()
    data = out.data
    assert data["core_ready"] is True
    assert data["ocr_ready"] is True
    assert data["ocr"]["available"] is True
    rapid = data["ocr"]["backends"][0]
    assert rapid["name"] == "rapidocr"
    assert rapid["installed"] is True
    assert rapid["usable"] is True
    assert rapid["is_default"] is True
    assert rapid["languages"] == ["id", "en"]
    assert out.warnings == []
    assert out.next == []
    assert "siap penuh" in out.markdown


def test_doctor_with_tesseract_fallback(monkeypatch):
    _setup_env(monkeypatch, core=True, rapid=False, pytesseract=True, binary="/usr/bin/tesseract")

    class Proc:
        stdout = "List of available languages (2):\neng\nind\n"

    calls: list[list[str]] = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return Proc()

    monkeypatch.setattr(doctor.subprocess, "run", fake_run)
    out = doctor.collect_doctor()
    data = out.data
    assert data["ocr_ready"] is True
    tesseract = data["ocr"]["backends"][1]
    assert tesseract["name"] == "tesseract"
    assert tesseract["usable"] is True
    assert tesseract["binary"] == "/usr/bin/tesseract"
    assert tesseract["languages"] == ["eng", "ind"]
    assert calls and calls[0][1] == "--list-langs"
    assert out.warnings == []


def test_tesseract_installed_without_binary_is_not_usable(monkeypatch):
    _setup_env(monkeypatch, core=True, rapid=False, pytesseract=True, binary=None)
    out = doctor.collect_doctor()
    tesseract = out.data["ocr"]["backends"][1]
    assert tesseract["installed"] is False
    assert tesseract["usable"] is False
    assert out.data["ocr_ready"] is False


def test_tesseract_languages_handles_errors(monkeypatch):
    assert doctor._tesseract_languages(None) == []

    def boom(*args, **kwargs):
        raise OSError("tidak ada binary")

    monkeypatch.setattr(doctor.subprocess, "run", boom)
    assert doctor._tesseract_languages("tesseract") == []

    class Timeout:
        def __init__(self):
            raise subprocess.TimeoutExpired(cmd="tesseract", timeout=5)

    monkeypatch.setattr(doctor.subprocess, "run", lambda *a, **k: Timeout())
    assert doctor._tesseract_languages("tesseract") == []


def test_real_environment_doctor_runs(monkeypatch):
    """With the real environment, doctor must still succeed (OCR present or not)."""

    out = doctor.collect_doctor()
    assert out.status == "ok"
    assert isinstance(out.data["core_ready"], bool)
    assert isinstance(out.data["ocr_ready"], bool)
    assert out.markdown.startswith("doreader doctor")


def test_probe_packages_uses_real_imports():
    packages = doctor._probe_packages()
    assert set(packages) == {spec.key for spec in doctor.PACKAGE_SPECS}
    for info in packages.values():
        assert set(info) >= {"installed", "version", "required", "role", "dist"}
