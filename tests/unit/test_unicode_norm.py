"""Unit tests for Unicode normalisation (FR-11: ligatures, odd spaces)."""

from __future__ import annotations

import pytest
from doreader.util.unicode_norm import (
    INVISIBLE_CHARS,
    LIGATURES,
    ODD_SPACES,
    collapse_line,
    normalize_block_text,
    normalize_text,
)


@pytest.mark.parametrize(("char", "replacement"), sorted(LIGATURES.items()))
def test_ligatures_expand(char, replacement):
    text = f"o{char}ce"
    assert normalize_text(text) == f"o{replacement}ce"


def test_common_ligature_sentence():
    assert normalize_text("\ufb01le \ufb02ow o\ufb03ce \ufb01rst") == "file flow office first"


def test_typographic_ligatures_inside_words():
    assert normalize_text("\ufb00\ufb01\ufb02\ufb03\ufb04\ufb05\ufb06") == "fffiflffifflstst"


@pytest.mark.parametrize("space", ODD_SPACES)
def test_odd_spaces_become_ascii_space(space):
    assert normalize_text(f"a{space}b") == "a b"


def test_odd_space_line():
    raw = "Kata\u00a0dengan\u2002spasi\u2003aneh\u2009sekali\u202fya\u3000nih"
    assert normalize_text(raw) == "Kata dengan spasi aneh sekali ya nih"


@pytest.mark.parametrize("invisible", INVISIBLE_CHARS)
def test_invisible_chars_are_removed(invisible):
    assert normalize_text(f"in{invisible}formasi") == "informasi"


def test_word_joiner_and_soft_hyphen_removed():
    assert normalize_text("lapor\u00adan") == "laporan"
    assert normalize_text("a\u200bb\u200cc\u200dd") == "abcd"


def test_line_endings_tabs_and_control_characters():
    raw = "baris1\r\nbaris2\rbaris3\tkolom\x00\x07\x1f akhir"
    assert normalize_text(raw) == "baris1\nbaris2\nbaris3 kolom akhir"


def test_newlines_are_preserved():
    assert normalize_text("a\n\nb\n") == "a\n\nb\n"


def test_nfc_composition():
    assert normalize_text("cafe\u0301") == "café"
    assert normalize_text("e\u0301") == "\u00e9"


def test_empty_input():
    assert normalize_text("") == ""
    assert normalize_block_text("") == ""


def test_collapse_line_trims_and_collapses_horizontal_spaces():
    assert collapse_line("  halo   dunia \t lagi ") == "halo dunia lagi"
    assert collapse_line("   ") == ""


def test_normalize_block_text_strips_outer_blank_lines_and_collapses_runs():
    raw = "\n\n  halo\u00a0 dunia  \n\n\n  baris kedua \n\n"
    assert normalize_block_text(raw) == "halo dunia\n\nbaris kedua"
