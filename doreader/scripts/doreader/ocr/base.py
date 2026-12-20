"""Pluggable OCR backend interface and language-code helpers (epic E4).

Setiap backend OCR mengimplementasikan tiga metode:

- ``available()`` -> bool: apakah backend siap dipakai di lingkungan ini.
- ``languages()`` -> list[str]: kode bahasa kanonik yang didukung (mis. ``id``, ``en``).
- ``recognize(image, lang)`` -> ``{"text": str, "confidence": float}``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ..result import UsageError

DEFAULT_OCR_LANG = "id+en"
DEFAULT_OCR_DPI = 300
MIN_OCR_DPI = 72
MAX_OCR_DPI = 600
OCR_INSTALL_COMMAND = "pip install -r requirements-ocr.txt"

# Alias kode bahasa yang lazim (Tesseract memakai kode 3 huruf).
LANGUAGE_ALIASES: dict[str, str] = {
    "id": "id",
    "ind": "id",
    "in": "id",
    "en": "en",
    "eng": "en",
}


class OcrBackend(ABC):
    """Abstract base class for OCR backends."""

    name: str = "base"
    dist: str = ""
    is_default: bool = False

    @abstractmethod
    def available(self) -> bool:
        """Return True when the backend can be used in this environment."""

    @abstractmethod
    def languages(self) -> list[str]:
        """Return canonical language codes supported by the backend."""

    @abstractmethod
    def recognize(self, image: Any, lang: str = DEFAULT_OCR_LANG) -> dict[str, Any]:
        """Recognise text in ``image`` (PIL Image) and return text + confidence."""


def canonical_language(code: str) -> str:
    """Map a language token to its canonical code (``ind`` -> ``id``, ``eng`` -> ``en``)."""

    token = code.strip().lower()
    return LANGUAGE_ALIASES.get(token, token)


def parse_language_spec(spec: str) -> list[str]:
    """Parse ``--lang`` such as ``id+en`` into canonical, de-duplicated tokens.

    Raises :class:`UsageError` (exit code 2) for syntactically invalid specs.
    """

    if not isinstance(spec, str) or not spec.strip():
        raise UsageError(
            "Nilai --lang kosong.",
            hint="Gunakan kode bahasa dipisah '+', mis. --lang id+en atau --lang en.",
            next=["doreader ocr --help"],
        )
    tokens: list[str] = []
    for raw in spec.split("+"):
        token = raw.strip().lower()
        if not token:
            raise UsageError(
                f"Format --lang tidak valid: {spec!r} (ada bagian kosong di antara '+').",
                hint="Gunakan kode bahasa dipisah '+', mis. --lang id+en atau --lang en.",
                next=["doreader ocr --help"],
            )
        if not token.isalpha() or not (2 <= len(token) <= 3):
            raise UsageError(
                f"Kode bahasa tidak valid pada --lang: {raw.strip()!r}.",
                hint="Gunakan kode bahasa 2-3 huruf, mis. --lang id+en atau --lang en.",
                next=["doreader ocr --help"],
            )
        canonical = canonical_language(token)
        if canonical not in tokens:
            tokens.append(canonical)
    return tokens


def normalize_language_spec(spec: str) -> str:
    """Return the canonical ``+``-joined language spec (e.g. ``ind+eng`` -> ``id+en``)."""

    return "+".join(parse_language_spec(spec))
