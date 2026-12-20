"""Unit tests for filesystem safety helpers (util/paths.py)."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from doreader.util.paths import (
    default_out_dir,
    ensure_within,
    is_within,
    resolve_input,
    safe_join,
    sanitize_filename,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("laporan.pdf", "laporan.pdf"),
        ("../../etc/passwd", "passwd"),
        ("..\\..\\windows\\system32\\evil.txt", "evil.txt"),
        ("folder/sub/laporan.pdf", "laporan.pdf"),
        ('nama:yang*aneh?"<>|.pdf', "nama_yang_aneh_____.pdf"),
        ("  spasi  ", "spasi"),
        ("...", "file"),
        ("", "file"),
        ("   ", "file"),
        ("laporan.pdf.", "laporan.pdf"),
        ("a\x00b.txt", "a_b.txt"),
    ],
)
def test_sanitize_filename(raw, expected):
    assert sanitize_filename(raw) == expected


def test_sanitize_filename_never_contains_separators():
    result = sanitize_filename("..\\..\\evil/../../path with space/doc.pdf")
    assert "/" not in result
    assert "\\" not in result
    assert ".." not in result
    assert result == "doc.pdf"


@pytest.mark.parametrize("reserved", ["con", "CON.txt", "nul", "com1.pdf", "LPT9.log"])
def test_sanitize_filename_windows_reserved(reserved):
    result = sanitize_filename(reserved)
    assert result.startswith("_")


def test_sanitize_filename_preserves_extension_when_truncating():
    name = "a" * 200 + ".pdf"
    result = sanitize_filename(name, max_length=30)
    assert len(result) <= 30
    assert result.endswith(".pdf")


def test_sanitize_filename_truncates_without_extension():
    result = sanitize_filename("b" * 200, max_length=25)
    assert result == "b" * 25


def test_sanitize_filename_custom_default_and_invalid_length():
    assert sanitize_filename("...", default="dokumen") == "dokumen"
    with pytest.raises(ValueError):
        sanitize_filename("abc", max_length=0)


def test_is_within_and_ensure_within(tmp_path):
    base = tmp_path / "out"
    base.mkdir()
    inside = base / "sub" / "file.txt"
    outside = tmp_path / "elsewhere.txt"
    assert is_within(base, inside) is True
    assert is_within(base, base) is True
    assert is_within(base, outside) is False
    assert is_within(base, base / ".." / "elsewhere.txt") is False

    resolved = ensure_within(base, inside)
    assert resolved == inside.resolve()
    with pytest.raises(ValueError):
        ensure_within(base, outside)
    with pytest.raises(ValueError):
        ensure_within(base, base / ".." / "elsewhere.txt")


def test_safe_join_sanitises_every_component(tmp_path):
    base = tmp_path / "out"
    base.mkdir()
    joined = safe_join(base, "../evil", "..\\..\\x.pdf")
    assert joined.parent == (base / "evil").resolve()
    assert joined.name == "x.pdf"
    assert is_within(base, joined)


def test_default_out_dir_under_system_temp():
    out = default_out_dir("laporan-tahunan")
    assert out == Path(tempfile.gettempdir()) / "doreader" / "laporan-tahunan"
    assert out.is_absolute()


@pytest.mark.parametrize("bad", ["", "../evil", "a/b", "a\\b", "..", "slug with space"])
def test_default_out_dir_rejects_unsafe_slug(bad):
    with pytest.raises(ValueError):
        default_out_dir(bad)


def test_resolve_input_expands_user(monkeypatch, tmp_path):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    resolved = resolve_input("~/docs/a.pdf")
    assert resolved.is_absolute()
    assert resolved.name == "a.pdf"
    assert str(tmp_path) in str(resolved)
