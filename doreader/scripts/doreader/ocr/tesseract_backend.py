"""Optional OCR backend: Tesseract via ``pytesseract`` (+ system binary)."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
from typing import Any

from .base import (
    DEFAULT_OCR_LANG,
    LANGUAGE_ALIASES,
    OcrBackend,
    parse_language_spec,
)

TO_TESSERACT: dict[str, str] = {
    "id": "ind",
    "en": "eng",
}

# Kode tessdata yang dikenal -> kode kanonik doreader.
FROM_TESSERACT: dict[str, str] = {
    "ind": "id",
    "eng": "en",
}


def _module_available() -> bool:
    try:
        return importlib.util.find_spec("pytesseract") is not None
    except (ImportError, ValueError):
        return False


def tesseract_binary() -> str | None:
    return shutil.which("tesseract")


def tesseract_raw_languages(binary: str | None) -> list[str]:
    """Return raw tessdata language codes reported by ``tesseract --list-langs``."""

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


class TesseractBackend(OcrBackend):
    """Tesseract OCR backend (optional; requires ``pytesseract`` + binary)."""

    name = "tesseract"
    dist = "pytesseract"
    is_default = False

    def __init__(self) -> None:
        self._raw_languages: list[str] | None = None
        self._binary: str | None = None
        self._probed = False

    def _probe(self) -> None:
        if self._probed:
            return
        self._probed = True
        self._binary = tesseract_binary()
        if _module_available() and self._binary:
            self._raw_languages = tesseract_raw_languages(self._binary)
        else:
            self._raw_languages = []

    def available(self) -> bool:
        self._probe()
        return bool(_module_available() and self._binary)

    def languages(self) -> list[str]:
        self._probe()
        if not self.available():
            return []
        canonical = {
            FROM_TESSERACT.get(code, LANGUAGE_ALIASES.get(code, code))
            for code in (self._raw_languages or [])
        }
        return sorted(canonical)

    def recognize(self, image: Any, lang: str = DEFAULT_OCR_LANG) -> dict[str, Any]:
        requested = parse_language_spec(lang)
        self._probe()
        if not self.available():
            raise RuntimeError("pytesseract atau binary tesseract tidak tersedia.")
        try:
            import pytesseract  # type: ignore[import-not-found]
            from pytesseract import Output  # type: ignore[import-not-found]
        except ImportError as exc:  # pragma: no cover - guarded by available()
            raise RuntimeError("Paket pytesseract tidak dapat diimpor.") from exc

        raw_available = set(self._raw_languages or [])
        tess_codes: list[str] = []
        for code in requested:
            mapped = TO_TESSERACT.get(code, code)
            if mapped not in raw_available:
                raise RuntimeError(
                    f"Bahasa '{code}' (tessdata '{mapped}') tidak tersedia di Tesseract."
                )
            tess_codes.append(mapped)
        tess_lang = "+".join(tess_codes)

        if self._binary:
            pytesseract.pytesseract.tesseract_cmd = self._binary
        data = pytesseract.image_to_data(
            image,
            lang=tess_lang,
            output_type=Output.DICT,
        )
        lines: dict[tuple[int, int, int], list[str]] = {}
        order: list[tuple[int, int, int]] = []
        scores: list[float] = []
        for index, raw_text in enumerate(data.get("text", [])):
            word = " ".join(str(raw_text or "").split())
            if not word:
                continue
            key = (
                int(data.get("block_num", [0] * (index + 1))[index] or 0),
                int(data.get("par_num", [0] * (index + 1))[index] or 0),
                int(data.get("line_num", [0] * (index + 1))[index] or 0),
            )
            if key not in lines:
                lines[key] = []
                order.append(key)
            lines[key].append(word)
            try:
                conf = float(data.get("conf", [0] * (index + 1))[index])
            except (TypeError, ValueError):
                conf = -1.0
            if conf >= 0:
                scores.append(conf / 100.0)
        text = "\n".join(" ".join(lines[key]) for key in order)
        confidence = round(sum(scores) / len(scores), 4) if scores else 0.0
        return {"text": text, "confidence": confidence}
