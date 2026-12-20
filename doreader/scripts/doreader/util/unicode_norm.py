"""Unicode normalisation for extracted document text (ligatures, odd spaces)."""

from __future__ import annotations

import re
import unicodedata

# Typographic ligatures that PDF fonts (and older DOCX) commonly emit.
LIGATURES: dict[str, str] = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
}

# Spaces that look like a normal space but are not U+0020.
ODD_SPACES = (
    "\u00a0",  # no-break space
    "\u1680",
    "\u2000",
    "\u2001",
    "\u2002",
    "\u2003",
    "\u2004",
    "\u2005",
    "\u2006",
    "\u2007",
    "\u2008",
    "\u2009",
    "\u200a",
    "\u202f",  # narrow no-break space
    "\u205f",
    "\u3000",  # ideographic space
)
_ODD_SPACE_TABLE = {ord(char): " " for char in ODD_SPACES}

# Zero-width / invisible characters that should never appear in extracted text.
INVISIBLE_CHARS = (
    "\u200b",  # zero-width space
    "\u200c",
    "\u200d",
    "\u2060",
    "\ufeff",  # BOM / zero-width no-break space
    "\u00ad",  # soft hyphen
)
_INVISIBLE_TABLE = {ord(char): None for char in INVISIBLE_CHARS}

_LIGATURE_TABLE = {ord(char): replacement for char, replacement in LIGATURES.items()}

# Control characters except newline and carriage return; tabs become spaces.
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HSPACE_RUN_RE = re.compile(r"[ \t]+")


def normalize_text(text: str) -> str:
    """Normalise extracted text without destroying line structure.

    - Expands typographic ligatures (``ﬁ`` → ``fi``).
    - Replaces odd spaces (NBSP, en/em spaces, ideographic space) with ``" "``.
    - Drops zero-width characters and soft hyphens.
    - Converts ``\\r\\n``/``\\r`` to ``\\n`` and tabs to spaces.
    - Applies Unicode NFC composition and strips stray control characters.
    """

    if not text:
        return ""
    result = text.translate(_LIGATURE_TABLE)
    result = result.translate(_ODD_SPACE_TABLE)
    result = result.translate(_INVISIBLE_TABLE)
    result = result.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    result = _CONTROL_RE.sub("", result)
    return unicodedata.normalize("NFC", result)


def collapse_line(line: str) -> str:
    """Strip a single line and collapse runs of horizontal spaces to one."""

    return _HSPACE_RUN_RE.sub(" ", line).strip()


def normalize_block_text(text: str) -> str:
    """Normalise and clean free text: per-line trim, collapse blank-line runs."""

    normalized = normalize_text(text)
    lines = [_HSPACE_RUN_RE.sub(" ", line).strip() for line in normalized.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    cleaned: list[str] = []
    blank = False
    for line in lines:
        if not line:
            if not blank:
                cleaned.append("")
            blank = True
        else:
            cleaned.append(line)
            blank = False
    return "\n".join(cleaned)
