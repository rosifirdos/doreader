"""OCR backend selection, language validation and result normalisation."""

from __future__ import annotations

import logging
import os
from typing import Any

from ..result import MissingDependencyError, UsageError
from ..util.unicode_norm import normalize_block_text
from .base import (
    DEFAULT_OCR_LANG,
    OCR_INSTALL_COMMAND,
    OcrBackend,
    parse_language_spec,
)
from .rapidocr_backend import RapidOcrBackend
from .tesseract_backend import TesseractBackend

logger = logging.getLogger("doreader")

BACKEND_ENV = "DOREADER_OCR_BACKEND"


def all_backends() -> list[OcrBackend]:
    """Return backend instances in automatic selection order."""

    return [RapidOcrBackend(), TesseractBackend()]


def select_backend(preferred: str | None = None) -> OcrBackend | None:
    """Choose the active OCR backend.

    Order: RapidOCR (default) -> Tesseract (optional). The environment variable
    ``DOREADER_OCR_BACKEND`` can force ``rapidocr``, ``tesseract``, ``auto`` or
    ``none`` (disable OCR). Returns ``None`` when no backend is usable.
    """

    choice = preferred if preferred is not None else os.environ.get(BACKEND_ENV, "auto")
    choice = str(choice).strip().lower() or "auto"
    if choice in ("none", "off", "disabled", "0"):
        return None
    if choice not in ("auto", "rapidocr", "tesseract"):
        raise UsageError(
            f"Nilai {BACKEND_ENV} tidak dikenal: {choice!r}.",
            hint="Gunakan 'auto', 'rapidocr', 'tesseract', atau 'none'.",
            next=["doreader doctor"],
        )
    backends = all_backends()
    if choice == "auto":
        for backend in backends:
            if backend.available():
                return backend
        return None
    for backend in backends:
        if backend.name == choice:
            return backend if backend.available() else None
    return None


def backend_report() -> list[dict[str, Any]]:
    """Structured availability report for all known OCR backends."""

    report: list[dict[str, Any]] = []
    for backend in all_backends():
        usable = bool(backend.available())
        languages = backend.languages() if usable else []
        entry: dict[str, Any] = {
            "name": backend.name,
            "dist": backend.dist,
            "installed": usable,
            "usable": usable,
            "is_default": backend.is_default,
            "languages": languages,
        }
        if backend.name == "tesseract":
            from .tesseract_backend import tesseract_binary

            entry["binary"] = tesseract_binary()
        report.append(entry)
    return report


def active_backend_name() -> str | None:
    """Name of the backend automatic selection would pick, or ``None``."""

    try:
        backend = select_backend()
    except UsageError:
        return None
    return backend.name if backend is not None else None


def validate_languages(backend: OcrBackend, lang: str) -> tuple[list[str], str]:
    """Validate request sintaks + dukungan bahasa; return ``(codes, normalized)``."""

    requested = parse_language_spec(lang)
    supported = backend.languages()
    supported_set = set(supported)
    if supported_set:
        unsupported = [code for code in requested if code not in supported_set]
        if unsupported:
            available = ", ".join(sorted(supported_set))
            raise UsageError(
                f"Bahasa OCR tidak didukung oleh backend {backend.name}: "
                f"{', '.join(unsupported)}.",
                hint=f"Bahasa tersedia untuk {backend.name}: {available}.",
                next=[f"doreader ocr --lang {DEFAULT_OCR_LANG} --help", "doreader doctor"],
                details={
                    "backend": backend.name,
                    "requested": requested,
                    "supported": sorted(supported_set),
                },
            )
    return requested, "+".join(requested)


def recognize_image(backend: OcrBackend, image: Any, lang: str) -> dict[str, Any]:
    """Run ``backend.recognize`` and normalise text/confidence with structured errors."""

    try:
        raw = backend.recognize(image, lang)
    except UsageError:
        raise
    except Exception as exc:  # noqa: BLE001 - backend failures become structured exit 5
        logger.debug("Backend OCR %s gagal: %s", backend.name, exc)
        raise MissingDependencyError(
            f"Backend OCR '{backend.name}' gagal memproses halaman: {exc}",
            hint=(
                f"Jalankan 'doreader doctor'. Coba pasang ulang backend: {OCR_INSTALL_COMMAND} "
                "atau gunakan fallback 'doreader pages'."
            ),
            next=["doreader doctor", OCR_INSTALL_COMMAND],
            details={"backend": backend.name},
        ) from None
    text_value = raw.get("text", "") if isinstance(raw, dict) else ""
    try:
        confidence = float(raw.get("confidence", 0.0)) if isinstance(raw, dict) else 0.0
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = max(0.0, min(1.0, confidence))
    text = normalize_block_text(str(text_value or ""))
    return {"text": text, "confidence": round(confidence, 4)}
