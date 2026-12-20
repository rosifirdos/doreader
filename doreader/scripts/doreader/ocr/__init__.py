"""Pluggable OCR backends: RapidOCR (default), Tesseract (optional) (epic E4)."""

from .base import (
    DEFAULT_OCR_DPI,
    DEFAULT_OCR_LANG,
    MAX_OCR_DPI,
    MIN_OCR_DPI,
    OCR_INSTALL_COMMAND,
    OcrBackend,
    canonical_language,
    normalize_language_spec,
    parse_language_spec,
)
from .cache import CACHE_FILENAME, OcrCache, make_cache_key
from .rapidocr_backend import RapidOcrBackend
from .service import (
    BACKEND_ENV,
    active_backend_name,
    all_backends,
    backend_report,
    recognize_image,
    select_backend,
    validate_languages,
)
from .tesseract_backend import TesseractBackend

__all__ = [
    "BACKEND_ENV",
    "CACHE_FILENAME",
    "DEFAULT_OCR_DPI",
    "DEFAULT_OCR_LANG",
    "MAX_OCR_DPI",
    "MIN_OCR_DPI",
    "OCR_INSTALL_COMMAND",
    "OcrBackend",
    "OcrCache",
    "RapidOcrBackend",
    "TesseractBackend",
    "active_backend_name",
    "all_backends",
    "backend_report",
    "canonical_language",
    "make_cache_key",
    "normalize_language_spec",
    "parse_language_spec",
    "recognize_image",
    "select_backend",
    "validate_languages",
]
