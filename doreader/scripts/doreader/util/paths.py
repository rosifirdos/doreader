"""Filesystem safety helpers: sanitized names, containment checks, default output dirs."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

DEFAULT_OUTPUT_ROOT = "doreader"
DEFAULT_FILENAME = "file"

WINDOWS_RESERVED_NAMES: frozenset[str] = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        *(f"com{i}" for i in range(1, 10)),
        *(f"lpt{i}" for i in range(1, 10)),
    }
)

_UNSAFE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanitize_filename(
    name: str,
    *,
    default: str = DEFAULT_FILENAME,
    max_length: int = 120,
) -> str:
    """Turn arbitrary text into a single safe filename component.

    Directory components are stripped, unsafe characters replaced with ``_``,
    trailing dots/spaces removed, length capped (extension preserved when
    possible) and Windows reserved device names prefixed with ``_``.
    """

    if max_length < 1:
        raise ValueError("max_length harus >= 1")
    candidate = str(name).replace("\\", "/")
    candidate = candidate.rsplit("/", 1)[-1]
    candidate = _UNSAFE_CHARS.sub("_", candidate).strip(" .")
    if not candidate:
        candidate = default
    if len(candidate) > max_length:
        stem, dot, ext = candidate.rpartition(".")
        if dot and stem and 0 < len(ext) <= 12:
            keep = max_length - len(ext) - 1
            trimmed = stem[:keep].rstrip(" .") if keep > 0 else ""
            candidate = f"{trimmed}.{ext}" if trimmed else candidate[:max_length].rstrip(" .")
        else:
            candidate = candidate[:max_length].rstrip(" .")
    if not candidate:
        candidate = default
    if candidate.split(".", 1)[0].lower() in WINDOWS_RESERVED_NAMES:
        candidate = f"_{candidate}"
    return candidate


def is_within(base: str | Path, target: str | Path) -> bool:
    """Return True when ``target`` resolves to ``base`` or a path inside it."""

    try:
        Path(target).resolve().relative_to(Path(base).resolve())
    except ValueError:
        return False
    return True


def ensure_within(base: str | Path, target: str | Path) -> Path:
    """Resolve ``target`` and raise ValueError when it escapes ``base``."""

    base_resolved = Path(base).resolve()
    target_resolved = Path(target).resolve()
    try:
        target_resolved.relative_to(base_resolved)
    except ValueError as exc:
        raise ValueError(f"Path keluar dari folder output: {target}") from exc
    return target_resolved


def safe_join(base: str | Path, *parts: str) -> Path:
    """Join sanitized single-component parts onto ``base``, guaranteed inside it."""

    base_resolved = Path(base).resolve()
    current = base_resolved
    for part in parts:
        cleaned = sanitize_filename(part)
        current = current / cleaned
        ensure_within(base_resolved, current)
    return current


_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def default_out_dir(slug: str) -> Path:
    """Default output folder for a document: ``<system temp>/doreader/<slug>``.

    ``slug`` must be a value produced by ``util.slug.slugify`` (lowercase ASCII
    alphanumerics separated by single hyphens).
    """

    if not slug or not _SLUG_RE.match(slug) or sanitize_filename(slug) != slug:
        raise ValueError(f"Slug tidak valid untuk nama folder: {slug!r}")
    return Path(tempfile.gettempdir()) / DEFAULT_OUTPUT_ROOT / slug


def resolve_input(path: str | Path) -> Path:
    """Expand ``~`` and return an absolute path (the file need not exist yet)."""

    return Path(path).expanduser().resolve()
