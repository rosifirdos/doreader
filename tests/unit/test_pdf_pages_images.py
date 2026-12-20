"""Unit tests for page-render and image-extraction helpers (FR-23, FR-24)."""

from __future__ import annotations

import pytest
from doreader.pdf.images import _resolve_extension, image_filename
from doreader.pdf.pages import (
    DEFAULT_DPI,
    MAX_DPI,
    MIN_DPI,
    page_filename,
    validate_dpi,
)
from doreader.result import UsageError


def test_default_dpi_and_page_filename():
    assert DEFAULT_DPI == 150
    assert page_filename(1) == "page-001.png"
    assert page_filename(123) == "page-123.png"


@pytest.mark.parametrize("dpi", [MIN_DPI, 72, 150, MAX_DPI])
def test_validate_dpi_accepts_bounds(dpi):
    assert validate_dpi(dpi) == dpi


@pytest.mark.parametrize("dpi", [0, 35, 601, -10])
def test_validate_dpi_rejects_out_of_range(dpi):
    with pytest.raises(UsageError) as info:
        validate_dpi(dpi)
    assert info.value.code == 2
    assert info.value.hint
    assert info.value.next


def test_image_filename_is_deterministic():
    assert image_filename(1, "png") == "image-001.png"
    assert image_filename(12, "jpeg") == "image-012.jpeg"


def test_resolve_extension_prefers_valid_declared_format():
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde"
    )
    ext, width, height = _resolve_extension("png", png)
    assert ext == "png"
    assert width in (None, 1)
    assert height in (None, 1)


def test_resolve_extension_sanitises_unknown_extension():
    ext, _width, _height = _resolve_extension("../../evil", b"not an image")
    assert ext == "bin"
    assert "/" not in ext and "." not in ext


def test_resolve_extension_uses_pillow_when_declared_missing(tmp_path):
    from PIL import Image

    path = tmp_path / "sample.png"
    Image.new("RGB", (3, 2), "red").save(path, format="PNG")
    ext, width, height = _resolve_extension(None, path.read_bytes())
    assert ext == "png"
    assert (width, height) == (3, 2)
