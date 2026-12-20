"""Unit tests for the --max-chars truncation helper."""

from __future__ import annotations

import pytest
from doreader.util.text import DEFAULT_MAX_CHARS, DEFAULT_TRUNCATION_HINT, truncate_text


def test_default_max_chars_is_40000():
    assert DEFAULT_MAX_CHARS == 40_000


def test_no_truncation_when_within_limit():
    result = truncate_text("halo dunia", 100)
    assert result.text == "halo dunia"
    assert result.truncated is False
    assert result.original_chars == 10
    assert result.limit == 100


def test_no_truncation_at_exact_limit():
    result = truncate_text("a" * 50, 50)
    assert result.text == "a" * 50
    assert result.truncated is False


def test_truncation_keeps_prefix_and_adds_marker():
    text = "".join(str(i % 10) for i in range(1000))
    result = truncate_text(text, 100)
    assert result.truncated is True
    assert result.original_chars == 1000
    assert result.limit == 100
    assert result.text.startswith(text[:100])
    assert "terpotong" in result.text
    assert "100 dari 1000 karakter" in result.text
    assert DEFAULT_TRUNCATION_HINT in result.text
    # The kept content is exactly the prefix; the marker is appended after it.
    assert len(result.text) > 100
    assert result.text[100:].startswith("\n\n[")


def test_truncation_custom_hint_and_empty_hint():
    with_hint = truncate_text("abcdefghij", 4, hint="Pakai --pages 2.")
    assert "Pakai --pages 2." in with_hint.text
    without_hint = truncate_text("abcdefghij", 4, hint="")
    assert without_hint.text == (
        "abcd\n\n[... terpotong: menampilkan 4 dari 10 karakter.]"
    )


def test_truncate_default_limit_applies():
    text = "x" * (DEFAULT_MAX_CHARS + 5)
    result = truncate_text(text)
    assert result.truncated is True
    assert result.text.startswith("x" * DEFAULT_MAX_CHARS)
    assert "40000 dari 40005 karakter" in result.text


def test_truncate_unicode_counts_characters_not_bytes():
    text = "é" * 20
    result = truncate_text(text, 10)
    assert result.text.startswith("é" * 10)
    assert result.original_chars == 20


@pytest.mark.parametrize("bad", [0, -1, -100])
def test_truncate_invalid_max_chars(bad):
    with pytest.raises(ValueError):
        truncate_text("abc", bad)
