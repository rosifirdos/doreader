"""Heuristics for PDF text-layer classification and garbled-text detection."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from ..util.unicode_norm import normalize_text

# A page with at least this many non-whitespace characters is always ``full``.
FULL_TEXT_CHAR_THRESHOLD = 200
# Below this character count, a page-sized image makes the page ``partial``.
PARTIAL_TEXT_CHAR_LIMIT = 120
# An image covering at least this fraction of the page counts as page-sized.
LARGE_IMAGE_COVERAGE = 0.6

# Thresholds for the garbled-text heuristic (PRD FR-15).
MIN_GARBLED_SAMPLE = 24
INVALID_RATIO_THRESHOLD = 0.15
MOJIBAKE_HITS_THRESHOLD = 3
LONG_TOKEN_LENGTH = 35
LONG_TOKEN_RATIO_THRESHOLD = 0.25
SYMBOL_TOKEN_RATIO_THRESHOLD = 0.4

_MOJIBAKE_RE = re.compile(
    r"(?:"
    r"Ã[\u0080-\u00bf\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc\u2013-\u203a\u20ac\u2122]"
    r"|Â[\u00a0-\u00bf]"
    r"|â€[\u0080-\u00ff\u2018-\u2026\u20ac\u2122]"
    r"|Ð[\u0080-\u00bf]"
    r"|Ñ[\u0080-\u00bf]"
    r"|ï»¿"
    r")"
)


@dataclass(frozen=True)
class PageTextInfo:
    """Text-layer classification for a single page (1-based page number)."""

    page: int
    text_layer: str  # "full" | "partial" | "none"
    chars: int
    has_large_image: bool = False
    text: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "text_layer": self.text_layer,
            "chars": self.chars,
        }


@dataclass(frozen=True)
class GarbledResult:
    """Result of the garbled-text heuristic."""

    suspected: bool
    valid_ratio: float
    invalid_ratio: float
    chars: int
    token_count: int
    avg_token_length: float
    long_token_ratio: float
    symbol_token_ratio: float
    mojibake_hits: int
    replacement_count: int
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "suspected": self.suspected,
            "valid_ratio": self.valid_ratio,
            "invalid_ratio": self.invalid_ratio,
            "chars": self.chars,
            "token_count": self.token_count,
            "avg_token_length": self.avg_token_length,
            "long_token_ratio": self.long_token_ratio,
            "symbol_token_ratio": self.symbol_token_ratio,
            "mojibake_hits": self.mojibake_hits,
            "replacement_count": self.replacement_count,
            "reasons": list(self.reasons),
        }


def _is_invalid_char(char: str) -> bool:
    if char == "\ufffd":
        return True
    category = unicodedata.category(char)
    if category in ("Cc", "Cf", "Co", "Cs", "Cn"):
        return True
    codepoint = ord(char)
    # Box-drawing and block-element glyphs are a common symptom of broken font maps.
    return 0x2500 <= codepoint <= 0x259F


def _has_large_image(page: Any) -> bool:
    """Return True when a page-sized raster image covers most of the page."""

    try:
        rect = page.rect
        page_area = float(rect.width) * float(rect.height)
        if page_area <= 0:
            return False
        images = page.get_image_info()
    except Exception:
        return False
    for image in images or []:
        bbox = image.get("bbox")
        if not bbox or len(bbox) != 4:
            continue
        x0, y0, x1, y1 = (float(value) for value in bbox)
        area = max(0.0, x1 - x0) * max(0.0, y1 - y0)
        if page_area > 0 and area / page_area >= LARGE_IMAGE_COVERAGE:
            return True
    return False


def analyze_page(page: Any, number: int, *, raw_text: str | None = None) -> PageTextInfo:
    """Classify a page's text layer as ``full``, ``partial`` or ``none``.

    ``number`` is the 1-based page number. ``raw_text`` may be supplied when the
    caller already extracted ``page.get_text("text")``.
    """

    if raw_text is None:
        try:
            raw_text = page.get_text("text")
        except Exception:
            raw_text = ""
    text = normalize_text(raw_text or "")
    chars = sum(1 for char in text if not char.isspace())

    if chars == 0:
        return PageTextInfo(page=number, text_layer="none", chars=0, text=text)

    if chars >= FULL_TEXT_CHAR_THRESHOLD:
        return PageTextInfo(page=number, text_layer="full", chars=chars, text=text)

    has_large_image = _has_large_image(page)
    if has_large_image and chars <= PARTIAL_TEXT_CHAR_LIMIT:
        return PageTextInfo(
            page=number,
            text_layer="partial",
            chars=chars,
            has_large_image=True,
            text=text,
        )
    return PageTextInfo(page=number, text_layer="full", chars=chars, text=text)


def overall_text_layer(infos: list[PageTextInfo]) -> str:
    """Aggregate per-page classifications into one document-level status."""

    if not infos:
        return "none"
    statuses = {info.text_layer for info in infos}
    if statuses == {"full"}:
        return "full"
    if statuses == {"none"}:
        return "none"
    return "partial"


def detect_garbled(text: str) -> GarbledResult:
    """Heuristically detect garbled text from invalid-character ratio and token shape."""

    normalized = normalize_text(text or "")
    non_ws = [char for char in normalized if not char.isspace()]
    chars = len(non_ws)
    invalid = sum(1 for char in non_ws if _is_invalid_char(char))
    replacement_count = sum(1 for char in non_ws if char == "\ufffd")
    invalid_ratio = round(invalid / chars, 4) if chars else 0.0
    valid_ratio = round(1.0 - invalid_ratio, 4) if chars else 1.0

    tokens = normalized.split()
    token_count = len(tokens)
    if token_count:
        avg_token_length = round(sum(len(token) for token in tokens) / token_count, 2)
        long_tokens = sum(1 for token in tokens if len(token) > LONG_TOKEN_LENGTH)
        long_token_ratio = round(long_tokens / token_count, 4)
        symbol_tokens = sum(1 for token in tokens if not any(char.isalnum() for char in token))
        symbol_token_ratio = round(symbol_tokens / token_count, 4)
    else:
        avg_token_length = 0.0
        long_token_ratio = 0.0
        symbol_token_ratio = 0.0

    mojibake_hits = len(_MOJIBAKE_RE.findall(normalized))

    reasons: list[str] = []
    if chars >= MIN_GARBLED_SAMPLE:
        if invalid_ratio >= INVALID_RATIO_THRESHOLD:
            reasons.append("invalid_chars")
        if replacement_count >= 2:
            reasons.append("replacement_char")
        if mojibake_hits >= MOJIBAKE_HITS_THRESHOLD:
            reasons.append("mojibake")
        if token_count >= 3 and long_token_ratio >= LONG_TOKEN_RATIO_THRESHOLD:
            reasons.append("long_tokens")
        if token_count >= 5 and symbol_token_ratio >= SYMBOL_TOKEN_RATIO_THRESHOLD:
            reasons.append("symbol_tokens")

    return GarbledResult(
        suspected=bool(reasons),
        valid_ratio=valid_ratio,
        invalid_ratio=invalid_ratio,
        chars=chars,
        token_count=token_count,
        avg_token_length=avg_token_length,
        long_token_ratio=long_token_ratio,
        symbol_token_ratio=symbol_token_ratio,
        mojibake_hits=mojibake_hits,
        replacement_count=replacement_count,
        reasons=tuple(reasons),
    )
