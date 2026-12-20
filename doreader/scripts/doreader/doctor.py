"""Environment diagnostics for ``doreader doctor``."""

from __future__ import annotations

import importlib.metadata
import importlib.util
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Any

from .ocr.rapidocr_backend import SUPPORTED_LANGUAGES as RAPIDOCR_LANGUAGES
from .result import CommandOutput


@dataclass(frozen=True)
class PackageSpec:
    key: str
    dist: str
    modules: tuple[str, ...]
    role: str
    required: bool


PACKAGE_SPECS: tuple[PackageSpec, ...] = (
    PackageSpec("pymupdf", "PyMuPDF", ("fitz", "pymupdf"), "PDF core", True),
    PackageSpec("pdfplumber", "pdfplumber", ("pdfplumber",), "PDF tables", True),
    PackageSpec("python-docx", "python-docx", ("docx",), "DOCX core", True),
    PackageSpec("pillow", "Pillow", ("PIL",), "Gambar & render", True),
    PackageSpec(
        "rapidocr-onnxruntime",
        "rapidocr-onnxruntime",
        ("rapidocr_onnxruntime",),
        "OCR default",
        False,
    ),
    PackageSpec(
        "pytesseract",
        "pytesseract",
        ("pytesseract",),
        "OCR opsional (butuh binary tesseract)",
        False,
    ),
)

CORE_KEYS: tuple[str, ...] = tuple(spec.key for spec in PACKAGE_SPECS if spec.required)
FORMATS_SUPPORTED: tuple[str, ...] = ("pdf", "docx")


def _module_available(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _dist_version(dist: str) -> str | None:
    try:
        return importlib.metadata.version(dist)
    except importlib.metadata.PackageNotFoundError:
        return None


def _tesseract_binary() -> str | None:
    return shutil.which("tesseract")


def _tesseract_languages(binary: str | None) -> list[str]:
    if not binary:
        return []
    try:
        proc = subprocess.run(
            [binary, "--list-langs"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    languages: list[str] = []
    for line in (proc.stdout or "").splitlines():
        token = line.strip()
        if not token or token.lower().startswith("list of available"):
            continue
        if " " in token or ":" in token:
            continue
        languages.append(token)
    return sorted(set(languages))


def _probe_packages() -> dict[str, dict[str, Any]]:
    packages: dict[str, dict[str, Any]] = {}
    for spec in PACKAGE_SPECS:
        installed = any(_module_available(module) for module in spec.modules)
        version = _dist_version(spec.dist) if installed else None
        packages[spec.key] = {
            "installed": installed,
            "version": version,
            "required": spec.required,
            "role": spec.role,
            "dist": spec.dist,
        }
    return packages


def _probe_ocr(packages: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rapid_installed = bool(packages["rapidocr-onnxruntime"]["installed"])
    pytesseract_installed = bool(packages["pytesseract"]["installed"])
    tesseract_binary = _tesseract_binary()
    tesseract_usable = bool(pytesseract_installed and tesseract_binary)
    tesseract_languages = _tesseract_languages(tesseract_binary) if tesseract_usable else []
    backends = [
        {
            "name": "rapidocr",
            "dist": "rapidocr-onnxruntime",
            "installed": rapid_installed,
            "usable": rapid_installed,
            "is_default": True,
            "languages": list(RAPIDOCR_LANGUAGES) if rapid_installed else [],
        },
        {
            "name": "tesseract",
            "dist": "pytesseract",
            "installed": bool(tesseract_usable),
            "usable": bool(tesseract_usable),
            "is_default": False,
            "binary": tesseract_binary,
            "languages": tesseract_languages,
        },
    ]
    return {
        "available": any(backend["usable"] for backend in backends),
        "default_backend": "rapidocr",
        "backends": backends,
    }


def _status(flag: bool) -> str:
    return "[ok]" if flag else "[missing]"


def _render_markdown(data: dict[str, Any], warnings: list[str]) -> str:
    py = data["python"]
    packages = data["packages"]
    lines = [
        "doreader doctor",
        f"Python    : {py['version']} ({py['implementation']}) - {py['platform']}",
        "Paket inti:",
    ]
    for key in CORE_KEYS:
        info = packages[key]
        version = info["version"] or "-"
        lines.append(f"  {_status(info['installed'])} {info['dist']} {version} ({info['role']})")
    lines.append("OCR (opsional):")
    for backend in data["ocr"]["backends"]:
        suffix = ""
        if backend["languages"]:
            suffix = f", bahasa: {', '.join(backend['languages'])}"
        lines.append(f"  {_status(backend['usable'])} {backend['name']}{suffix}")
    formats = ", ".join(fmt.upper() for fmt in data["formats_supported"])
    lines.append(f"Format    : {formats}")
    if data["core_ready"] and data["ocr_ready"]:
        summary = "siap penuh (PDF, DOCX, OCR)"
    elif data["core_ready"]:
        summary = "siap untuk PDF & DOCX (OCR belum aktif)"
    else:
        summary = "belum siap: ada pustaka inti yang belum terpasang"
    lines.append(f"Status    : {summary}")
    if warnings:
        lines.append("Peringatan:")
        lines.extend(f"  - {warning}" for warning in warnings)
    return "\n".join(lines) + "\n"


def collect_doctor() -> CommandOutput:
    """Probe Python, packages, OCR backends and supported formats."""

    packages = _probe_packages()
    missing_core = [key for key in CORE_KEYS if not packages[key]["installed"]]
    ocr = _probe_ocr(packages)

    warnings: list[str] = []
    next_steps: list[str] = []
    if missing_core:
        names = ", ".join(packages[key]["dist"] for key in missing_core)
        warnings.append(
            f"Pustaka inti belum terpasang: {names}. Jalankan: pip install -r requirements.txt"
        )
        next_steps.append("pip install -r requirements.txt")
    if not ocr["available"]:
        warnings.append(
            "Backend OCR belum terpasang (opsional, dibutuhkan untuk PDF scan): "
            "pip install -r requirements-ocr.txt"
        )
        if not missing_core:
            next_steps.append("pip install -r requirements-ocr.txt")

    data: dict[str, Any] = {
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "executable": sys.executable,
            "platform": platform.platform(),
        },
        "packages": packages,
        "ocr": ocr,
        "formats_supported": list(FORMATS_SUPPORTED),
        "core_ready": not missing_core,
        "ocr_ready": bool(ocr["available"]),
    }
    return CommandOutput(
        data=data,
        markdown=_render_markdown(data, warnings),
        warnings=warnings,
        next=next_steps,
    )
