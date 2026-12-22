"""Default OCR backend: RapidOCR (``rapidocr-onnxruntime``, pip-only, offline)."""

from __future__ import annotations

import importlib.util
import threading
from typing import Any

from .base import DEFAULT_OCR_LANG, OcrBackend, parse_language_spec

# Model PP-OCRv4 yang dibundel mendukung teks Latin/Inggris dan Mandarin;
# bahasa Indonesia memakai jalur pengenalan Latin yang sama.
SUPPORTED_LANGUAGES: tuple[str, ...] = ("id", "en")

_ENGINE: Any | None = None
_ENGINE_LOCK = threading.Lock()


def _module_available() -> bool:
    try:
        return importlib.util.find_spec("rapidocr_onnxruntime") is not None
    except (ImportError, ValueError):
        return False


def _get_engine() -> Any:
    """Lazily construct the RapidOCR engine (model load is expensive)."""

    global _ENGINE
    if _ENGINE is None:
        with _ENGINE_LOCK:
            if _ENGINE is None:
                from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found]

                _ENGINE = RapidOCR()
    return _ENGINE


def reset_engine_cache() -> None:
    """Drop the cached engine instance (used by tests)."""

    global _ENGINE
    with _ENGINE_LOCK:
        _ENGINE = None


def _line_key(item: Any) -> tuple[float, float, str]:
    box = item[0]
    try:
        left = min(float(point[0]) for point in box)
        top = min(float(point[1]) for point in box)
    except Exception:  # noqa: BLE001 - malformed boxes sort deterministically last
        left = float("inf")
        top = float("inf")
    return (top, left, str(item[1]))


def _sort_lines(lines: list[Any]) -> list[Any]:
    """Sort OCR boxes into reading order (top-to-bottom, left-to-right).

    Boxes whose vertical positions differ by only a few pixels belong to the
    same visual row; order them by x within that row.
    """

    if not lines:
        return []
    keyed = []
    for item in lines:
        try:
            box = item[0]
            top = min(float(point[1]) for point in box)
            bottom = max(float(point[1]) for point in box)
            height = max(bottom - top, 1.0)
        except Exception:  # noqa: BLE001
            top, height = float("inf"), 1.0
        keyed.append((top, height, item))
    keyed.sort(key=lambda entry: (entry[0], _line_key(entry[2])))
    heights = sorted(entry[1] for entry in keyed if entry[1] < float("inf"))
    tolerance = max(8.0, (heights[len(heights) // 2] if heights else 20.0) * 0.5)
    rows: list[list[tuple[float, float, Any]]] = []
    for top, _height, item in keyed:
        if rows and abs(top - rows[-1][0][0]) <= tolerance:
            rows[-1].append((top, _line_key(item)[1], item))
        else:
            rows.append([(top, _line_key(item)[1], item)])
    ordered: list[Any] = []
    for row in rows:
        row.sort(key=lambda entry: (entry[1], entry[0]))
        ordered.extend(entry[2] for entry in row)
    return ordered


class RapidOcrBackend(OcrBackend):
    """RapidOCR ONNX Runtime backend (default)."""

    name = "rapidocr"
    dist = "rapidocr-onnxruntime"
    is_default = True

    def available(self) -> bool:
        return _module_available()

    def languages(self) -> list[str]:
        if not self.available():
            return []
        return list(SUPPORTED_LANGUAGES)

    def recognize(self, image: Any, lang: str = DEFAULT_OCR_LANG) -> dict[str, Any]:
        parse_language_spec(lang)
        if not self.available():
            raise RuntimeError("Paket rapidocr-onnxruntime tidak terpasang.")
        import numpy as np

        if hasattr(image, "convert"):
            array = np.array(image.convert("RGB"))
        elif isinstance(image, (bytes, bytearray)):
            import io

            from PIL import Image

            with Image.open(io.BytesIO(bytes(image))) as opened:
                array = np.array(opened.convert("RGB"))
        else:
            array = np.asarray(image)

        engine = _get_engine()
        # RapidOCR instances are not guaranteed re-entrant; serialise inference
        # so ``batch --jobs N`` produces identical results to sequential runs.
        with _ENGINE_LOCK:
            raw_result, _elapse = engine(array)
        lines = [
            item
            for item in (raw_result or [])
            if item and len(item) >= 3 and str(item[1]).strip()
        ]
        ordered = _sort_lines(lines)
        texts: list[str] = []
        scores: list[float] = []
        for item in ordered:
            text = " ".join(str(item[1]).split())
            if not text:
                continue
            texts.append(text)
            try:
                scores.append(float(item[2]))
            except (TypeError, ValueError):
                continue
        text = "\n".join(texts)
        confidence = round(sum(scores) / len(scores), 4) if scores and texts else 0.0
        return {"text": text, "confidence": confidence}
