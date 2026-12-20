"""Unit tests for deterministic slugs (util/slug.py)."""

from __future__ import annotations

import pytest
from doreader.util.slug import DEFAULT_SLUG, MAX_SLUG_LENGTH, slugify, unique_slug


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Laporan Tahunan 2026.pdf", "laporan-tahunan-2026-pdf"),
        ("  Banyak   spasi  ", "banyak-spasi"),
        ("Café / Crème — Brûlée", "cafe-creme-brulee"),
        ("PROPOSAL___final!!!", "proposal-final"),
        ("---", "document"),
        ("", "document"),
        ("...", "document"),
        ("日本語", "document"),
        ("inv-001", "inv-001"),
        ("A_B.C", "a-b-c"),
    ],
)
def test_slugify_normalises_text(text, expected):
    assert slugify(text) == expected


def test_slugify_is_deterministic():
    text = "Laporan Keuangan Triwulan III — 2026"
    assert slugify(text) == slugify(text)
    assert slugify(text) == "laporan-keuangan-triwulan-iii-2026"


def test_slugify_empty_uses_custom_default():
    assert slugify("!!!", default="dokumen") == "dokumen"
    assert DEFAULT_SLUG == "document"


@pytest.mark.parametrize("reserved", ["con", "CON", "prn", "aux", "nul", "com1", "lpt9"])
def test_slugify_avoids_windows_reserved_names(reserved):
    slug = slugify(reserved)
    assert slug != reserved.lower()
    assert slug.startswith(reserved.lower())
    assert slug.endswith("-document")


def test_slugify_respects_max_length():
    text = "kata " * 50
    slug = slugify(text)
    assert len(slug) <= MAX_SLUG_LENGTH
    assert not slug.endswith("-")
    assert slug == slugify(text)

    short = slugify("abcdefghij", max_length=5)
    assert short == "abcde"


def test_slugify_reserved_respects_max_length():
    slug = slugify("con", max_length=8)
    assert len(slug) <= 8
    assert slug != "con"
    assert slug == "con-"

    tiny = slugify("nul", max_length=3)
    assert len(tiny) <= 3
    assert tiny.lower() not in {"nul"}


def test_slugify_invalid_max_length():
    with pytest.raises(ValueError):
        slugify("abc", max_length=0)


def test_unique_slug():
    assert unique_slug("laporan", []) == "laporan"
    assert unique_slug("laporan", ["lain"]) == "laporan"
    assert unique_slug("laporan", ["laporan"]) == "laporan-2"
    assert unique_slug("laporan", ["laporan", "laporan-2"]) == "laporan-3"
    assert unique_slug("laporan", {"laporan", "laporan-2", "laporan-4"}) == "laporan-3"
