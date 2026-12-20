"""Deterministic, filesystem-safe slugs for output folders."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from .paths import WINDOWS_RESERVED_NAMES

DEFAULT_SLUG = "document"
MAX_SLUG_LENGTH = 60

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def slugify(text: str, *, max_length: int = MAX_SLUG_LENGTH, default: str = DEFAULT_SLUG) -> str:
    """Return a lowercase ASCII slug.

    Deterministic for the same input: accents are folded, runs of non
    alphanumeric characters become a single ``-``, leading/trailing ``-`` are
    stripped, Windows reserved device names get ``-<default>`` appended and an
    empty result falls back to ``default``.
    """

    if max_length < 1:
        raise ValueError("max_length harus >= 1")
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = _NON_ALNUM.sub("-", ascii_text).strip("-")
    if len(slug) > max_length:
        slug = slug[:max_length].rstrip("-")
    if not slug:
        slug = default
    if slug.lower() in WINDOWS_RESERVED_NAMES:
        suffix = f"-{default}"
        if len(slug) + len(suffix) <= max_length:
            slug = f"{slug}{suffix}"
        elif len(slug) < max_length:
            slug = f"{slug}-"
        else:
            slug = f"{slug[: max_length - 1]}_"
    return slug


def unique_slug(base: str, taken: Iterable[str]) -> str:
    """Return ``base``, or ``base-2``, ``base-3``, ... if it is already taken."""

    taken_set = set(taken)
    if base not in taken_set:
        return base
    index = 2
    while f"{base}-{index}" in taken_set:
        index += 1
    return f"{base}-{index}"
